"""Headless generation entry point.

Run with the Blender binary (CI):

    blender --background --factory-startup --python blender/generate.py -- \
        --recipe requests/latest.json --output-dir out

or with the ``bpy`` PyPI module (local testing):

    python blender/generate.py --recipe examples/hero-character.json \
        --output-dir out --name-offset ""

Arguments (after ``--`` when invoked through the ``blender`` binary):
    --recipe PATH         recipe JSON file
    --recipe-json STR     recipe JSON string (takes precedence)
    --output-dir PATH     output folder (default: out/)
    --file-name SLUG      base name for output files (default: recipe slug)
"""

from __future__ import annotations

import argparse
import json
import os
import sys

# Make sibling modules importable regardless of how we were launched.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

import recipes as recipe_mod  # noqa: E402


def _parse_args(argv):
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    parser = argparse.ArgumentParser(description="Procedural model generator")
    parser.add_argument("--recipe", default=None, help="Path to recipe JSON")
    parser.add_argument("--recipe-json", default=None, help="Recipe JSON string")
    parser.add_argument("--output-dir", default="out")
    parser.add_argument("--file-name", default=None)
    parser.add_argument("--name-offset", default=None)
    parser.add_argument("--draco", action="store_true",
                        help="force Draco mesh compression (overrides recipe)")
    return parser.parse_args(argv)


def _load_recipe(args):
    if args.recipe_json:
        raw = json.loads(args.recipe_json)
    elif args.recipe:
        with open(args.recipe, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    else:
        raw = {}
    return recipe_mod.normalize_recipe(raw)


def main(argv=None):
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    recipe = _load_recipe(args)
    if args.draco:
        recipe["draco"] = True
    preset_cfg = recipe_mod.preset_config(recipe["preset"])
    preset_cfg["preset"] = recipe["preset"]

    bpy.ops.wm.read_factory_settings(use_empty=True)

    gen = recipe["generator"]
    if gen == "character":
        import humanoid
        humanoid.build(recipe, preset_cfg)
    elif gen == "robot":
        import robot
        robot.build(recipe, preset_cfg)
    elif gen == "creature":
        import creature
        creature.build(recipe, preset_cfg)
    elif gen == "car":
        import car
        car.build(recipe, preset_cfg)
    elif gen in ("sword", "tree", "rock", "shield"):
        import props
        props.build(recipe, preset_cfg)
    else:  # pragma: no cover - normalize_recipe already guards this
        raise ValueError(f"Unknown generator: {gen}")

    out_dir = os.path.abspath(args.output_dir)
    os.makedirs(out_dir, exist_ok=True)
    file_name = args.file_name or recipe["slug"]
    out_glb = os.path.join(out_dir, f"{file_name}.glb")
    out_blend = os.path.join(out_dir, f"{file_name}.blend")

    import common
    info = common.finish_and_export(recipe, preset_cfg, out_glb, out_blend)

    meta = {
        "schema_version": recipe_mod.SCHEMA_VERSION,
        "name": recipe["name"],
        "slug": recipe["slug"],  # model slug from the name (not the output file name)
        "generator": gen,
        "preset": recipe["preset"],
        "seed": recipe["seed"],
        "animation": recipe["animation"],
        "params": recipe["params"],
        "recipe": recipe,
        "output": info,
    }
    meta_path = os.path.join(out_dir, f"{file_name}.meta.json")
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    recipe_path = os.path.join(out_dir, f"{file_name}.recipe.json")
    with open(recipe_path, "w", encoding="utf-8") as fh:
        json.dump(recipe, fh, indent=2)

    print(f"GENERATION_OK generator={gen} preset={recipe['preset']} "
          f"blender={bpy.app.version_string} glb={out_glb} "
          f"triangles={info['triangles']} bones={len(info['bones'])} "
          f"animation={info['clip']}")
    return meta


if __name__ == "__main__":
    main()
