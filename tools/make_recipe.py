#!/usr/bin/env python3
"""Build a validated recipe JSON from CLI flags (used locally and in CI).

Examples:
    python3 tools/make_recipe.py --generator character --preset high \
        --seed 7 --name "Forest Hero" --set height=1.9 --set outfit=fantasy \
        --out requests/latest.json

    python3 tools/make_recipe.py --generator car --preset medium \
        --set style=suv --set color=#2050a0 --random-seed
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys


def _load_recipes_module():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "blender", "recipes.py")
    spec = importlib.util.spec_from_file_location("pmg_recipes", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _coerce(value):
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value


def main(argv=None):
    recipes = _load_recipes_module()
    parser = argparse.ArgumentParser(description="Create a generator recipe")
    parser.add_argument("--generator", default="character", choices=recipes.GENERATORS)
    parser.add_argument("--preset", default="medium", choices=recipes.PRESETS)
    parser.add_argument("--name", default="Untitled Model")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--random-seed", action="store_true")
    parser.add_argument("--animation", default=None, help="animation clip (overrides param)")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                        help="generator param override, repeatable")
    parser.add_argument("--params-json", default=None, help="JSON object of params")
    parser.add_argument("--draco", action="store_true",
                        help="enable Draco mesh compression in the Blender build")
    parser.add_argument("--out", default="requests/latest.json")
    args = parser.parse_args(argv)

    params = {}
    if args.params_json:
        params.update(json.loads(args.params_json))
    for item in args.set:
        if "=" not in item:
            parser.error(f"--set expects KEY=VALUE, got {item!r}")
        key, value = item.split("=", 1)
        params[key.strip()] = _coerce(value.strip())
    if args.animation:
        params["animation"] = args.animation

    # Explicit CLI params are validated strictly (unknown keys, bad enum
    # values, out-of-range numbers fail here instead of being silently
    # clamped/fallen back by normalize_recipe — beta finding F1/§10.43).
    param_errors = recipes.explicit_param_errors(args.generator, params)
    if param_errors:
        parser.error("; ".join(param_errors))

    raw = {
        "schema_version": recipes.SCHEMA_VERSION,
        "name": args.name,
        "generator": args.generator,
        "preset": args.preset,
        "seed": recipes.random_seed() if args.random_seed else args.seed,
        "animation": {"clip": params.get("animation", "idle"), "fps": args.fps},
        "params": params,
        "draco": bool(args.draco),
    }
    recipe = recipes.normalize_recipe(raw)
    out_text = json.dumps(recipe, indent=2) + "\n"
    if args.out == "-":
        sys.stdout.write(out_text)
    else:
        folder = os.path.dirname(os.path.abspath(args.out))
        os.makedirs(folder, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(out_text)
        print(f"WROTE {args.out} generator={recipe['generator']} preset={recipe['preset']} seed={recipe['seed']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
