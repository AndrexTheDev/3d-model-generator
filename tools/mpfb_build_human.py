#!/usr/bin/env python3
"""Build a photorealistic human with MPFB2 from a ModelForge recipe.

CI-only, opt-in path (see docs/PIPELINE.md §10.9): MPFB2 must be installed
as a Blender extension first (tools/setup_mpfb.sh). The recipe's character
fields (height/weight/muscle/skin/hair/outfit) are mapped to MPFB macro
targets and assets, the built-in "game_engine" rig is added, and a .blend +
.glb are written to --output-dir.

Honest limitations:
- This produces a rigged human in rest pose. Our procedural animation clips
  target ModelForge's own armature bone names/axes, so clip retargeting to
  the GameEngine rig is a separate step (bone-name mapping tables ship with
  MPFB2 under src/build_utilities/translate_game_engine_to_rigify.csv).
- Clothes/hair/skin from the makehuman_system_assets pack are used when
  present (configure the MPFB assets directory); otherwise a plain
  Principled skin material in the recipe's skin colour is applied.

Run inside Blender:
    blender -b --factory-startup -P tools/mpfb_build_human.py -- \
        --recipe recipe.json --output-dir out [--file-name model]
"""

from __future__ import annotations

import argparse
import importlib
import json
import math
import os
import sys


def dynamic_import(absolute_package_str, key):
    """MPFB2 quirk (from their script_samples): extensions end up at unknown
    places in the module hierarchy, so find the loaded package by suffix."""
    for amod in list(sys.modules):
        if amod.endswith(absolute_package_str):
            mod = importlib.import_module(amod)
            if not hasattr(mod, key):
                raise AttributeError(f"Module {amod} does not have attribute {key}")
            return getattr(mod, key)
    raise ValueError(f"No module found with name ending in {absolute_package_str}")


def clamp01(v):
    return max(0.0, min(1.0, float(v)))


def main():
    parser = argparse.ArgumentParser(description="Build a human with MPFB2 from a recipe")
    parser.add_argument("--recipe", required=True)
    parser.add_argument("--output-dir", default="out")
    parser.add_argument("--file-name", default="model")
    # Blender passes its own arguments before "--"; strip them (same
    # pattern as blender/generate.py) or argparse treats our options as
    # positionals and exits with code 2.
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args, _ = parser.parse_known_args(argv)

    import bpy

    with open(args.recipe, "r", encoding="utf-8") as fh:
        recipe = json.load(fh)
    params = recipe.get("params", {})

    def load_services():
        return (
            dynamic_import("mpfb.services.humanservice", "HumanService"),
            dynamic_import("mpfb.services.targetservice", "TargetService"),
            dynamic_import("mpfb.services.assetservice", "AssetService"),
            dynamic_import("mpfb.entities.objectproperties", "HumanObjectProperties"),
            dynamic_import("mpfb.services.locationservice", "LocationService"),
        )

    try:
        (HumanService, TargetService, AssetService,
         HumanObjectProperties, LocationService) = load_services()
    except ValueError as exc:
        # Installed but not registered/imported in this process (pip `bpy`
        # module, or Blender launched with --factory-startup): enable the
        # extension by module name so its services import, then retry.
        enabled = False
        for module_name in ("bl_ext.user_default.mpfb", "mpfb"):
            try:
                bpy.ops.preferences.addon_enable(module=module_name)
                enabled = True
                break
            except Exception:
                continue
        if not enabled:
            for candidate in ("bl_ext.user_default.mpfb.services.humanservice",
                              "mpfb.services.humanservice"):
                try:
                    importlib.import_module(candidate)
                    enabled = True
                    break
                except Exception:
                    continue
        if not enabled:
            raise SystemExit(
                "MPFB2 is not installed/enabled in this Blender. "
                "Run tools/setup_mpfb.sh first (see docs/PIPELINE.md §10.9)."
            ) from exc
        (HumanService, TargetService, AssetService,
         HumanObjectProperties, LocationService) = load_services()

    os.makedirs(args.output_dir, exist_ok=True)

    # --- Base human + macro proportions from the recipe ------------------- #
    human = HumanService.create_human()
    height_m = float(params.get("height", 1.75))
    macro = {
        "gender": 0.5,  # ModelForge recipes are gender-neutral
        "age": 0.4,
        "muscle": clamp01(params.get("muscle", 0.45)),
        "weight": clamp01(params.get("weight", 0.5)),
        "height": clamp01((height_m - 1.4) / 0.8),
    }
    for name, value in macro.items():
        try:
            HumanObjectProperties.set_value(name, value, entity_reference=human)
        except Exception as exc:  # target missing in this MPFB version
            print(f"MPFB: macro target {name!r} skipped ({exc})")
    try:
        TargetService.reapply_macro_details(human)
    except Exception as exc:
        print(f"MPFB: reapply_macro_details skipped ({exc})")

    # Optional detail targets (only when bundled files exist).
    try:
        targets_root = LocationService.get_mpfb_data("targets")
        nose_w = float(params.get("nose_size", 1.0)) - 1.0
        if abs(nose_w) > 0.05:
            fname = "nose-volume-incr.target.gz" if nose_w > 0 else "nose-volume-decr.target.gz"
            path = os.path.join(targets_root, "nose", fname)
            if os.path.exists(path):
                TargetService.load_target(human, path, weight=abs(nose_w))
    except Exception as exc:
        print(f"MPFB: detail targets skipped ({exc})")

    # --- Skin ------------------------------------------------------------- #
    skin_hex = str(params.get("skin_color", "#c68863"))
    skin_applied = False
    for skin_name in ("young_caucasian_female.mhmat", "young_male.mhmat", "default.mhmat"):
        try:
            skin_path = AssetService.find_asset_absolute_path(skin_name, asset_subdir="skins")
        except Exception:
            skin_path = None
        if skin_path:
            try:
                HumanService.set_character_skin(skin_path, human, skin_type="GAMEENGINE")
                skin_applied = True
                print(f"MPFB: skin material {skin_name}")
                break
            except Exception as exc:
                print(f"MPFB: skin {skin_name} failed ({exc})")
    if not skin_applied:
        mat = bpy.data.materials.new("ModelForgeSkin")
        mat.use_nodes = True
        rgb = tuple(int(skin_hex[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        # sRGB -> linear for the Principled base colour
        lin = tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (*lin, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.55
        if human.data and hasattr(human.data, "materials"):
            human.data.materials.clear()
            human.data.materials.append(mat)
        print("MPFB: fallback Principled skin material (system assets not configured)")

    # --- Rig -------------------------------------------------------------- #
    rig = HumanService.add_builtin_rig(human, "game_engine")
    print(f"MPFB: game_engine rig added ({rig.name if rig else 'no rig object returned'})")

    # --- Eyes / hair / clothes (system assets pack when available) -------- #
    def try_asset(candidates, subdir, asset_type):
        for fname in candidates:
            try:
                path = AssetService.find_asset_absolute_path(fname, asset_subdir=subdir)
            except Exception:
                path = None
            if not path:
                continue
            try:
                HumanService.add_mhclo_asset(path, human, asset_type=asset_type,
                                             material_type="GAMEENGINE")
                print(f"MPFB: {asset_type} <- {fname}")
                return
            except Exception as exc:
                print(f"MPFB: {asset_type} {fname} failed ({exc})")
        print(f"MPFB: {asset_type} skipped (assets not found in {subdir}/)")

    try_asset(["low-poly.mhclo"], "eyes", "Eyes")
    hair_style = str(params.get("hair_style", "short"))
    hair_map = {
        "short": ["short01.mhclo", "short02.mhclo"],
        "long": ["long01.mhclo"],
        "ponytail": ["ponytail01.mhclo"],
        "bun": ["bun01.mhclo"],
        "mohawk": ["mohawk01.mhclo"],
        "curly": ["curly01.mhclo"],
        "bald": [],
    }
    try_asset(hair_map.get(hair_style, []), "hair", "Hair")
    outfit_assets = {
        "casual": ["casualsuit01.mhclo"],
        "sport": ["sport01.mhclo"],
        "formal": ["suit01.mhclo", "blazer01.mhclo"],
        "fantasy": ["robe01.mhclo"],
        "armor": ["armour01.mhclo", "armor01.mhclo"],
        "dress": ["dress01.mhclo"],
        "scifi": ["scifi01.mhclo"],
        "rogue": ["robe01.mhclo", "cloak01.mhclo"],
        "mage": ["robe01.mhclo"],
    }
    try_asset(outfit_assets.get(str(params.get("outfit", "casual")), []), "clothes", "Clothes")

    # --- Exact height: scale the whole character to the recipe height ----- #
    bpy.context.view_layer.update()
    corners = [human.matrix_world @ __import__("mathutils").Vector(c) for c in human.bound_box]
    current_h = max(c.z for c in corners) - min(c.z for c in corners)
    if current_h > 1e-6 and abs(current_h - height_m) > 0.005:
        s = height_m / current_h
        human.scale = (human.scale.x * s, human.scale.y * s, human.scale.z * s)
        bpy.context.view_layer.update()
        print(f"MPFB: scaled to recipe height {height_m:.2f} m (was {current_h:.2f} m)")

    # --- Export ------------------------------------------------------------ #
    export_root = human
    try:
        ExportService = dynamic_import("mpfb.services.exportservice", "ExportService")
        ObjectService = dynamic_import("mpfb.services.objectservice", "ObjectService")
        export_root = ExportService.create_character_copy(human, name_suffix="_export")
        export_basemesh = ObjectService.find_object_of_type_amongst_nearest_relatives(
            export_root, "Basemesh")
        if export_basemesh:
            ExportService.bake_modifiers_remove_helpers(
                export_basemesh, bake_masks=True, bake_subdiv=False,
                remove_helpers=True, also_proxy=True)
    except Exception as exc:
        print(f"MPFB: export-copy/bake skipped ({exc}); exporting the working character")

    # Clean the scene down to the export hierarchy before saving/exporting:
    # 1) drop proxy/helper meshes and weightless skinned meshes (they would
    #    export as glTF skins whose primitives lack JOINTS_0/WEIGHTS_0);
    # 2) delete everything else outside the export copy (factory Cube/
    #    Camera/Light and the working character + rig) so the GLB holds
    #    exactly one skinned character.
    removed = []
    for obj in list(bpy.data.objects):
        if obj.type != "MESH" or obj == export_basemesh:
            continue
        arm_mods = [m for m in obj.modifiers if m.type == "ARMATURE"]
        if "proxy" in obj.name.lower() or (arm_mods and len(obj.vertex_groups) == 0):
            removed.append(obj.name)
            bpy.data.objects.remove(obj, do_unlink=True)
    keep_names = set()
    roots = []
    if export_basemesh is not None:
        roots.append(export_basemesh)
        for m in export_basemesh.modifiers:
            if m.type == "ARMATURE" and m.object:
                roots.append(m.object)
    if export_root is not None and hasattr(export_root, "children"):
        roots.append(export_root)
    elif export_root is not None:
        roots.extend(list(export_root.objects))

    def _collect(o):
        keep_names.add(o.name)
        for c in o.children:
            _collect(c)

    for r in roots:
        _collect(r)
    if export_basemesh is not None and keep_names:
        for obj in list(bpy.data.objects):
            if obj.name not in keep_names:
                removed.append(obj.name)
                bpy.data.objects.remove(obj, do_unlink=True)
    if removed:
        print(f"MPFB: removed non-export objects: {removed}")

    blend_path = os.path.join(args.output_dir, f"{args.file_name}.blend")
    glb_path = os.path.join(args.output_dir, f"{args.file_name}.glb")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    bpy.ops.export_scene.gltf(filepath=glb_path, export_format="GLB",
                              export_apply=True, export_yup=True)

    # NB: `rig` (the working armature) was deleted by the cleanup above;
    # touching it now would raise ReferenceError. The export armature is
    # the only armature left in the scene.
    armature = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    bones = [b.name for b in armature.data.bones] if armature else []
    triangles = 0
    for ob in bpy.data.objects:
        if ob.type == "MESH":
            ob.data.calc_loop_triangles()
            triangles += len(ob.data.loop_triangles)
    meta = {
        "generator": "character-mpfb",
        "name": recipe.get("name", "MPFB Human"),
        "preset": recipe.get("preset", "photoreal"),
        "seed": recipe.get("seed"),
        "triangles": triangles,
        "bones": bones,
        "animations": [],
        "photoreal": True,
        "note": "Rigged rest-pose human from MPFB2; clip retargeting not wired yet (see PIPELINE §10.9).",
    }
    with open(os.path.join(args.output_dir, f"{args.file_name}.meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    print(f"MPFB_BUILD_OK glb={glb_path} triangles={triangles} bones={len(bones)}")


if __name__ == "__main__":
    main()
