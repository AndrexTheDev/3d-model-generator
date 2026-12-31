#!/usr/bin/env python3
"""Render a quick Cycles preview of a generated .blend (local QA tool).

    python -m ... no — run it inside Blender's Python or the ``bpy`` module:
    python tools/render_preview.py --blend out/model.blend --output preview.png --frame 40

This is a local/developer tool only; CI does not render (GitHub runners have
no GPU).  It loads the .blend, adds a camera + sun light, and renders one
frame with Cycles on the CPU.
"""

from __future__ import annotations

import argparse
import math
import os
import sys

import bpy
from mathutils import Vector


def _look_at(cam, target):
    direction = Vector(target) - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def main(argv=None):
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1 :]
    parser = argparse.ArgumentParser(description="Render a preview frame from a .blend")
    parser.add_argument("--blend", required=True)
    parser.add_argument("--output", default="preview.png")
    parser.add_argument("--frame", type=int, default=1)
    parser.add_argument("--samples", type=int, default=24)
    parser.add_argument("--size", type=int, default=640)
    parser.add_argument("--angle", default="front", choices=("front", "side", "three-quarter", "back"))
    args = parser.parse_args(argv)

    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(args.blend))
    scene = bpy.context.scene
    scene.frame_set(args.frame)

    # Frame the whole scene bounds.
    corners = []
    for obj in scene.objects:
        if obj.type == "MESH":
            for c in obj.bound_box:
                corners.append(obj.matrix_world @ Vector(c))
    if not corners:
        raise SystemExit("no meshes to render")
    xs = [c.x for c in corners]; ys = [c.y for c in corners]; zs = [c.z for c in corners]
    center = Vector(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2))
    span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs), 0.5)
    dist = span * 2.1

    cam_data = bpy.data.cameras.new("PreviewCam")
    cam = bpy.data.objects.new("PreviewCam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam_data.clip_end = dist * 10
    if args.angle == "front":
        cam.location = center + Vector((span * 0.35, -dist, span * 0.10))
    elif args.angle == "side":
        cam.location = center + Vector((dist, 0, span * 0.10))
    elif args.angle == "back":
        cam.location = center + Vector((-span * 0.35, dist, span * 0.15))
    else:
        cam.location = center + Vector((dist * 0.62, -dist * 0.72, span * 0.30))
    _look_at(cam, center)

    sun_data = bpy.data.lights.new("PreviewSun", type="SUN")
    sun_data.energy = 3.0
    sun = bpy.data.objects.new("PreviewSun", sun_data)
    scene.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(55), math.radians(10), math.radians(25))

    world = bpy.data.worlds["World"] if "World" in bpy.data.worlds else bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.55, 0.60, 0.68, 1.0)
        bg.inputs[1].default_value = 0.55

    scene.render.engine = "CYCLES"
    scene.cycles.samples = args.samples
    scene.cycles.use_denoising = True
    try:
        scene.cycles.device = "CPU"
    except Exception:
        pass
    scene.render.resolution_x = args.size
    scene.render.resolution_y = args.size
    scene.render.resolution_percentage = 100
    # Honour the requested extension (CI gallery thumbnails use .jpg).
    # Blender renamed ImageFormatSettings.format -> .file_format (4.x/5.x).
    def _set_image_format(value):
        settings = scene.render.image_settings
        for attr in ("file_format", "format"):
            if hasattr(settings, attr):
                setattr(settings, attr, value)
                return
    lower = args.output.lower()
    if lower.endswith((".jpg", ".jpeg")):
        _set_image_format("JPEG")
        scene.render.image_settings.quality = 82
    else:
        _set_image_format("PNG")
    scene.render.filepath = os.path.abspath(args.output)
    bpy.ops.render.render(write_still=True)
    print(f"PREVIEW_OK {scene.render.filepath}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
