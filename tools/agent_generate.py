#!/usr/bin/env python3
"""Headless one-command generation for scripts and AI agents (no GPU needed).

    python3 tools/agent_generate.py --generator character --preset medium \\
        --set glasses=round --set beard=full --thumbnail --out-dir out/hero

Pipeline: recipe (flags or --recipe file) -> Blender build -> strict GLB
validation -> optional Cycles thumbnail -> optional gallery publish.

Blender is used headlessly in whichever form is available, CPU-only:

- the ``bpy`` PyPI wheel importable by the current interpreter
  (``pip install bpy``), generation runs as a subprocess of this interpreter;
- or a ``blender`` binary on PATH, generation runs via ``--python``.

Agent contract:

- Diagnostics/progress go to stderr; exactly one JSON object goes to stdout.
- Exit codes: 0 ok (or dry run), 1 generation/validation failure,
  2 environment missing (no bpy module and no blender binary).
- ``--dry-run`` only builds + writes the recipe JSON (no Blender needed),
  so agents can validate designs in plain-Python sandboxes first.
- ``--count N --random-params`` writes N seeded variants in one call.

See docs/PIPELINE.md section 10.15 for the full description.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import shutil
import subprocess
import sys
import time

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOL_DIR)
BLENDER_DIR = os.path.join(REPO_ROOT, "blender")
GENERATE_PY = os.path.join(BLENDER_DIR, "generate.py")
RENDER_PREVIEW_PY = os.path.join(TOOL_DIR, "render_preview.py")

ENV_HINT = (
    "No Blender available. Headless options (CPU-only, no GPU needed): "
    "`pip install bpy` in this interpreter, or put a `blender` binary on "
    "PATH. Use --dry-run to validate recipes without Blender."
)

_recipes_mod = None
_validate_mod = None
_publish_mod = None


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_recipes():
    global _recipes_mod
    if _recipes_mod is None:
        _recipes_mod = _load_module("pmg_recipes", os.path.join(BLENDER_DIR, "recipes.py"))
    return _recipes_mod


def coerce(value):
    """Coerce a --set value the same way make_recipe.py does."""
    low = value.lower()
    if low in ("true", "false"):
        return low == "true"
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def parse_set_items(items, params_json=None):
    params = {}
    if params_json:
        params.update(json.loads(params_json))
    for item in items or []:
        if "=" not in item:
            raise ValueError(f"--set expects KEY=VALUE, got {item!r}")
        key, value = item.split("=", 1)
        params[key.strip()] = coerce(value.strip())
    return params


def randomize_params(recipes_mod, generator, seed, base=None):
    """Fill every param from the spec ranges (seeded); colors keep defaults."""
    rng = random.Random(seed)
    out = {}
    for name, (kind, lo, hi, default) in recipes_mod.PARAM_SPECS[generator].items():
        if name == "animation":
            continue
        if kind == "float":
            out[name] = round(rng.uniform(lo, hi), 3)
        elif kind == "int":
            out[name] = rng.randint(lo, hi)
        elif kind == "enum":
            out[name] = rng.choice(list(lo))
        elif kind == "bool":
            out[name] = rng.random() < 0.35
        else:  # color: keep the curated default
            out[name] = default
    if base:
        out.update(base)
    return out


def build_recipe(recipes_mod, *, generator, preset, name, seed, animation, fps, params, draco):
    raw = {
        "schema_version": recipes_mod.SCHEMA_VERSION,
        "name": name,
        "generator": generator,
        "preset": preset,
        "seed": seed,
        "animation": {"clip": animation, "fps": fps},
        "params": dict(params),
        "draco": bool(draco),
    }
    return recipes_mod.normalize_recipe(raw)


def detect_environment():
    """Report how Blender can be driven headlessly (never imports bpy)."""
    bpy_ok = importlib.util.find_spec("bpy") is not None
    env_bin = os.environ.get("BLENDER_BIN")
    blender_bin = env_bin if env_bin and os.path.isfile(env_bin) else shutil.which("blender")
    if bpy_ok:
        mode = "bpy"
    elif blender_bin:
        mode = "binary"
    else:
        mode = "none"
    return {"mode": mode, "bpy": bpy_ok, "blender_binary": blender_bin}


def _effective_argv(argv):
    """Allow `blender --python agent_generate.py -- <args>` invocation."""
    args = list(argv) if argv is not None else sys.argv[1:]
    if "--" in args:
        args = args[args.index("--") + 1:]
    return args


def _log(*parts):
    print("[agent_generate]", *parts, file=sys.stderr, flush=True)


def _run(cmd, timeout):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def run_generation(env, recipe_path, out_dir, timeout):
    """Run blender/generate.py via pip-bpy subprocess or blender binary."""
    os.makedirs(out_dir, exist_ok=True)
    gen_args = ["--recipe", recipe_path, "--output-dir", out_dir, "--file-name", "model"]
    if env["mode"] == "binary":
        cmd = [env["blender_binary"], "-b", "--factory-startup", "--python",
               GENERATE_PY, "--"] + gen_args
    else:  # bpy wheel in this interpreter
        cmd = [sys.executable, GENERATE_PY] + gen_args
    _log("generate:", " ".join(cmd))
    proc = _run(cmd, timeout)
    glb = os.path.join(out_dir, "model.glb")
    if proc.returncode != 0 or not os.path.exists(glb):
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        raise RuntimeError("generation failed: " + " | ".join(tail))
    return proc


def run_thumbnail(env, blend_path, thumb_path, angle, frame, samples, size, timeout):
    args = ["--blend", blend_path, "--output", thumb_path, "--angle", angle,
            "--frame", str(frame), "--samples", str(samples), "--size", str(size)]
    if env["mode"] == "binary":
        cmd = [env["blender_binary"], "-b", "--factory-startup", "--python",
               RENDER_PREVIEW_PY, "--"] + args
    else:
        cmd = [sys.executable, RENDER_PREVIEW_PY] + args
    _log("thumbnail:", " ".join(cmd))
    proc = _run(cmd, timeout)
    if proc.returncode != 0 or not os.path.exists(thumb_path):
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        raise RuntimeError("thumbnail render failed: " + " | ".join(tail))


def validate_glb_file(path):
    global _validate_mod
    if _validate_mod is None:
        _validate_mod = _load_module("pmg_validate_glb", os.path.join(TOOL_DIR, "validate_glb.py"))
    info, errors, warnings = _validate_mod.parse_glb(path)
    return {"valid": not errors, "errors": errors, "warnings": warnings,
            "bytes": info.get("bytes"), "sha256": info.get("sha256")}


def publish_item(out_dir, repo_root):
    global _publish_mod
    if _publish_mod is None:
        _publish_mod = _load_module("pmg_publish_model", os.path.join(TOOL_DIR, "publish_model.py"))
    return _publish_mod.publish(out_dir, repo_root)


def _read_meta(out_dir):
    path = os.path.join(out_dir, "model.meta.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


# Built-in batch profiles: named default sets for repeatable agent runs.
# Keys mirror CLI flags (generator/preset/animation/count/random_params/
# thumbnail/publish/draco/name/params). Precedence: explicit CLI -->
# --recipe file --> profile --> built-in defaults.
PROFILES = {
    "knight": {
        "generator": "character", "preset": "high", "animation": "idle",
        "params": {"outfit": "armor", "hair_style": "short", "beard": "short"},
    },
    "archmage": {
        "generator": "character", "preset": "high", "animation": "idle",
        "params": {"outfit": "mage", "hair_style": "long", "beard": "full",
                   "glasses": "round"},
    },
    "overlander": {
        "generator": "car", "preset": "high", "animation": "idle",
        "params": {"style": "suv", "bullbar": True, "roof_box": True},
    },
    "forest-spirit": {
        "generator": "creature", "preset": "medium", "animation": "idle",
        "params": {"wings": "large", "mane": "long", "tail_style": "long",
                   "horns": "antlers", "ears": "pointy"},
    },
    "creature-batch": {
        "generator": "creature", "preset": "medium", "count": 6,
        "random_params": True,
    },
    "game-ready": {"generator": "character", "preset": "low", "draco": True},
    "smoke": {"generator": "sword", "preset": "low"},
}


def parse_args(argv):
    recipes_mod = load_recipes()
    p = argparse.ArgumentParser(
        description="Headless model generation for scripts/AI agents (see PIPELINE.md 10.15)")
    p.add_argument("--generator", choices=recipes_mod.GENERATORS, default=None)
    p.add_argument("--preset", choices=recipes_mod.PRESETS, default=None)
    p.add_argument("--name", default=None)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--animation", default=None, help="animation clip name")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                   help="generator param override, repeatable")
    p.add_argument("--params-json", default=None, help="JSON object of params")
    p.add_argument("--draco", action="store_true", help="enable Draco compression in the build")
    p.add_argument("--recipe", default=None, help="existing recipe JSON file to build")
    p.add_argument("--out-dir", default=os.path.join("out", "agent-model"))
    p.add_argument("--count", type=int, default=None,
                   help="number of items (seeds seed..seed+count-1); default 1 or profile count")
    p.add_argument("--random-params", action="store_true",
                   help="randomize params per item from spec ranges (seeded)")
    p.add_argument("--dry-run", action="store_true",
                   help="only write recipe JSON; no Blender required")
    p.add_argument("--thumbnail", action="store_true", help="render thumbnail.jpg (Cycles, CPU)")
    p.add_argument("--thumb-angle", default="three-quarter",
                   choices=("front", "side", "three-quarter", "back"))
    p.add_argument("--thumb-frame", type=int, default=1)
    p.add_argument("--thumb-samples", type=int, default=24)
    p.add_argument("--publish", action="store_true", help="publish into docs/models gallery")
    p.add_argument("--repo-root", default=REPO_ROOT)
    p.add_argument("--skip-validate", action="store_true")
    p.add_argument("--timeout", type=int, default=900, help="per-subprocess timeout seconds")
    p.add_argument("--list-generators", action="store_true",
                   help="print generator/preset/clip overview as JSON and exit (no Blender needed)")
    p.add_argument("--profile", metavar="NAME", default=None,
                   help="built-in profile (see --list-profiles); CLI flags override it")
    p.add_argument("--list-profiles", action="store_true",
                   help="print built-in profiles as JSON and exit")
    p.add_argument("--doctor", action="store_true",
                   help="print environment report (python, bpy, blender) as JSON and exit")
    p.add_argument("--describe", metavar="GENERATOR", default=None,
                   help="print one generator's full parameter spec as JSON and exit")
    return p.parse_args(argv)


def describe_generator(recipes_mod, name):
    """Machine-readable spec of one generator (params, ranges, clips)."""
    specs = recipes_mod.PARAM_SPECS.get(name, {})
    params = {}
    for pname, (kind, lo, hi, default) in specs.items():
        entry = {"type": kind, "default": default}
        if kind == "enum":
            entry["values"] = list(lo)
        elif kind in ("float", "int"):
            entry["min"], entry["max"] = lo, hi
        params[pname] = entry
    return {
        "generator": name,
        "presets": list(recipes_mod.PRESET_TABLE),
        "clips": list(recipes_mod.ANIMATION_CLIPS.get(name, ())),
        "params": params,
    }


def main(argv=None):
    args = parse_args(_effective_argv(argv))
    recipes_mod = load_recipes()

    # Pure introspection: no Blender environment required, exit 0.
    if args.doctor:
        env = detect_environment()
        import platform
        bpy_version = None
        if env["bpy"]:
            try:
                import bpy as _bpy  # noqa: F401  (probe only; generation runs in a subprocess)
                bpy_version = ".".join(str(x) for x in _bpy.app.version)
            except Exception:
                bpy_version = "unknown"
        payload = {
            "status": "ok" if env["mode"] != "none" else "environment_missing",
            "environment": env,
            "python": platform.python_version(),
            "bpy_version": bpy_version,
            "repo_root": os.path.abspath(args.repo_root),
            "hint": None if env["mode"] != "none" else ENV_HINT,
        }
        print(json.dumps(payload, indent=2))
        return 0 if env["mode"] != "none" else 2
    if args.list_generators:
        payload = {
            "status": "ok",
            "generators": [
                {"generator": g,
                 "param_count": len(recipes_mod.PARAM_SPECS.get(g, {})),
                 "clips": list(recipes_mod.ANIMATION_CLIPS.get(g, ()))}
                for g in recipes_mod.GENERATORS
            ],
            "presets": list(recipes_mod.PRESET_TABLE),
        }
        print(json.dumps(payload, indent=2))
        return 0
    if args.describe:
        if args.describe not in recipes_mod.GENERATORS:
            payload = {"status": "invalid_arguments",
                       "error": f"unknown generator: {args.describe}",
                       "generators": list(recipes_mod.GENERATORS), "results": []}
            print(json.dumps(payload, indent=2))
            return 1
        payload = {"status": "ok", **describe_generator(recipes_mod, args.describe)}
        print(json.dumps(payload, indent=2))
        return 0
    if args.list_profiles:
        payload = {"status": "ok", "profiles": [
            {"name": name, "profile": prof}
            for name, prof in sorted(PROFILES.items())]}
        print(json.dumps(payload, indent=2))
        return 0
    env = detect_environment()
    started = time.time()

    base_recipe = None
    if args.recipe:
        with open(args.recipe, encoding="utf-8") as fh:
            base_recipe = recipes_mod.normalize_recipe(json.load(fh))
    profile = {}
    if args.profile:
        if args.profile not in PROFILES:
            payload = {"status": "invalid_arguments", "environment": env,
                       "error": f"unknown profile: {args.profile}",
                       "profiles": sorted(PROFILES), "results": []}
            print(json.dumps(payload, indent=2))
            return 1
        profile = PROFILES[args.profile]
    random_params = bool(args.random_params or profile.get("random_params", False))
    if random_params and base_recipe is not None:
        payload = {"status": "invalid_arguments", "environment": env,
                   "error": "random params cannot be combined with --recipe", "results": []}
        print(json.dumps(payload, indent=2))
        return 1

    generator = args.generator or (base_recipe or {}).get("generator") \
        or profile.get("generator") or "character"
    preset = args.preset or (base_recipe or {}).get("preset") \
        or profile.get("preset") or "medium"
    base_seed = args.seed if args.seed is not None else (base_recipe or {}).get("seed", 42)
    base_params = dict((base_recipe or {}).get("params", {}))
    try:
        explicit_params = parse_set_items(args.set, args.params_json)
    except (ValueError, json.JSONDecodeError) as exc:
        payload = {"status": "invalid_arguments", "environment": env,
                   "error": f"invalid --set/--params-json: {exc}", "results": []}
        print(json.dumps(payload, indent=2))
        return 1
    # Explicit CLI params are programmer intent: validate strictly instead
    # of letting normalize_recipe silently clamp/fall back (beta F1/§10.43).
    param_errors = recipes_mod.explicit_param_errors(generator, explicit_params)
    if param_errors:
        payload = {"status": "invalid_arguments", "environment": env,
                   "error": "; ".join(param_errors), "errors": param_errors,
                   "results": []}
        print(json.dumps(payload, indent=2))
        return 1
    base_clip = args.animation or (base_recipe or {}).get("animation", {}).get("clip") \
        or profile.get("animation") or base_params.get("animation") or "idle"
    draco = bool(args.draco or profile.get("draco", False)
                 or (base_recipe or {}).get("draco", False))
    count = args.count if args.count is not None else int(profile.get("count", 1) or 1)
    thumbnail = bool(args.thumbnail or profile.get("thumbnail", False))
    publish = bool(args.publish or profile.get("publish", False))

    if not args.dry_run and env["mode"] == "none":
        payload = {"status": "environment_missing", "environment": env,
                   "hint": ENV_HINT, "results": []}
        print(json.dumps(payload, indent=2))
        _log("environment missing;", ENV_HINT)
        return 2

    results = []
    for i in range(max(count, 1)):
        seed_i = base_seed + i
        name_i = args.name or (base_recipe or {}).get("name") \
            or profile.get("name") or f"{generator}-{seed_i}"
        params_i = dict(profile.get("params", {}))
        params_i.update(base_params)
        if random_params:
            params_i = randomize_params(recipes_mod, generator, seed_i)
        params_i.update(explicit_params)
        clip_i = explicit_params.get("animation", base_clip)
        recipe = build_recipe(recipes_mod, generator=generator, preset=preset, name=name_i,
                              seed=seed_i, animation=clip_i, fps=args.fps,
                              params=params_i, draco=draco)
        item_dir = args.out_dir if count == 1 else os.path.join(args.out_dir, f"item-{i:03d}")
        os.makedirs(item_dir, exist_ok=True)
        recipe_path = os.path.join(item_dir, "recipe.json")
        with open(recipe_path, "w", encoding="utf-8") as fh:
            json.dump(recipe, fh, indent=2)
            fh.write("\n")
        item = {"index": i, "seed": seed_i, "generator": recipe["generator"],
                "preset": recipe["preset"], "name": recipe["name"], "slug": recipe["slug"],
                "output_dir": os.path.abspath(item_dir), "recipe": os.path.abspath(recipe_path)}
        _log(f"item {i}: seed={seed_i} clip={clip_i} -> {item_dir}")
        if args.dry_run:
            item["status"] = "dry-run"
            item["params"] = recipe["params"]
            results.append(item)
            continue
        t0 = time.time()
        try:
            run_generation(env, os.path.abspath(recipe_path), os.path.abspath(item_dir), args.timeout)
            meta = _read_meta(item_dir)
            output = meta.get("output", {})
            item["files"] = {
                "glb": os.path.join(item_dir, "model.glb"),
                "blend": os.path.join(item_dir, "model.blend"),
                "meta": os.path.join(item_dir, "model.meta.json"),
            }
            item["triangles"] = output.get("triangles")
            item["bones"] = len(output.get("bones", []))
            item["bytes"] = os.path.getsize(item["files"]["glb"]) \
                if os.path.exists(item["files"]["glb"]) else None
            if not args.skip_validate:
                v = validate_glb_file(item["files"]["glb"])
                item["validation"] = v
                if not v["valid"]:
                    item["status"] = "validation_failed"
                    item["error"] = "; ".join(v["errors"][:5])
                    results.append(item)
                    continue
            if thumbnail:
                thumb = os.path.join(item_dir, "thumbnail.jpg")
                run_thumbnail(env, item["files"]["blend"], thumb, args.thumb_angle,
                              args.thumb_frame, args.thumb_samples, 480,
                              min(args.timeout, 600))
                item["files"]["thumbnail"] = thumb
            if publish:
                entry = publish_item(item_dir, args.repo_root)
                item["published_id"] = entry.get("id")
            item["status"] = "ok"
        except Exception as exc:  # generation/thumbnail/publish failure
            item["status"] = "failed"
            item["error"] = str(exc)
        item["duration_seconds"] = round(time.time() - t0, 2)
        results.append(item)

    if args.dry_run:
        overall, code = "dry-run", 0
    elif all(r.get("status") == "ok" for r in results):
        overall, code = "ok", 0
    else:
        overall, code = "failed", 1
    payload = {"status": overall, "environment": env, "count": len(results),
               "duration_seconds": round(time.time() - started, 2), "results": results}
    print(json.dumps(payload, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
