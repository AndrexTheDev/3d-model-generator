"""Procedural car generator (sedan / SUV / sports / pickup) with spinning
wheels and body-motion animation (idle / drive / turntable)."""

from __future__ import annotations

import math

import bpy
from mathutils import Vector

from common import (
    add_bevel,
    assign_material,
    box,
    ellipse_ring,
    limb,
    loft,
    make_material,
    parent_object,
    set_seed,
    torus,
)


def _v(x, y, z):
    return Vector((float(x), float(y), float(z)))


def _key(obj, frame, loc=None, rot=None):
    if loc is not None:
        obj.location = loc
        obj.keyframe_insert(data_path="location", frame=frame)
    if rot is not None:
        obj.rotation_euler = rot
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)


def build(recipe, cfg):
    p = recipe["params"]
    seed = recipe["seed"]
    set_seed(seed)
    style = p["style"]
    length = p["length"]
    width = p["width"]
    tex_size = cfg["texture"]
    radial = cfg["radial"]
    detail = cfg["detail"]
    bevel_seg = cfg["bevel"]

    # Style shaping factors
    if style == "suv":
        body_h = p["body_height"] * 1.35
        cabin_len_frac, cabin_h = 0.52, 0.42
        nose_drop = 0.55
        wheel_r_base = 0.36
    elif style == "sports":
        body_h = p["body_height"] * 0.82
        cabin_len_frac, cabin_h = 0.38, 0.30
        nose_drop = 0.25
        wheel_r_base = 0.34
    elif style == "pickup":
        body_h = p["body_height"] * 1.18
        cabin_len_frac, cabin_h = 0.36, 0.40
        nose_drop = 0.85
        wheel_r_base = 0.38
    else:  # sedan
        body_h = p["body_height"]
        cabin_len_frac, cabin_h = 0.46, 0.36
        nose_drop = 0.45
        wheel_r_base = 0.33

    wheel_r = wheel_r_base * p["wheel_size"] * (length / 4.3)
    ground_clear = wheel_r * 0.92
    body_bottom = ground_clear
    body_top = body_bottom + body_h
    half_len = length / 2.0
    # Front of car is -Y.
    front_y = -half_len
    rear_y = half_len

    paint = make_material("CarPaint", p["color"], roughness=0.32, metallic=0.65,
                          texture_kind="metal", texture_size=tex_size, seed=seed + 17)
    glass = make_material("Glass", p["glass_tint"], roughness=0.05, metallic=0.15, alpha=0.92)
    dark = make_material("Trim", "#1d2126", roughness=0.6, metallic=0.3)
    rim = make_material("Rim", p["rim_color"], roughness=0.28, metallic=0.95,
                        texture_kind="metal", texture_size=max(tex_size // 2, 256), seed=seed + 19)
    tire = make_material("Tire", "#17181a", roughness=0.92, texture_kind="fabric",
                         texture_size=max(tex_size // 2, 256), seed=seed + 23)
    headlight = make_material("Headlight", "#fff2cf", roughness=0.15, emission="#ffe9b0", emission_strength=2.0)
    taillight = make_material("Taillight", "#c01824", roughness=0.2, emission="#e01a28", emission_strength=1.6)
    chrome = make_material("Chrome", "#d5d9de", roughness=0.15, metallic=1.0)

    body_parts = []  # parented to body_root for bob animation
    root = bpy.data.objects.new("CarRoot", None)
    bpy.context.collection.objects.link(root)
    body_root = bpy.data.objects.new("CarBodyRoot", None)
    bpy.context.collection.objects.link(body_root)
    body_root.parent = root

    def add_body(obj):
        body_parts.append(obj)
        parent_object(obj, body_root)
        return obj

    # ------------------------- Main body loft ---------------------------- #
    # Cross-sections along Y; rounded-rectangle-ish superellipse rings.
    def section(y, w_scale, top_scale, center_z=None):
        cz = body_bottom + body_h * 0.52 if center_z is None else center_z
        hw = width * 0.5 * w_scale
        hh = body_h * 0.5 * top_scale
        ring = []
        seg = radial
        for i in range(seg):
            a = 2 * math.pi * i / seg
            # Superellipse exponent ~3 gives flattish sides/top (car-like).
            c, s = math.cos(a), math.sin(a)
            px = math.copysign(abs(c) ** 0.62, c) * hw
            pz = math.copysign(abs(s) ** 0.62, s) * hh
            if pz < 0:
                pz *= 0.82  # flatter underside
            ring.append(_v(px, y, cz + pz))
        return ring

    sections = []
    if style == "sports":
        prof = [(-half_len, 0.86, 0.42), (-half_len * 0.78, 0.97, 0.62), (-half_len * 0.35, 1.0, 0.86),
                (half_len * 0.25, 1.0, 0.94), (half_len * 0.75, 0.96, 0.82), (half_len, 0.90, 0.66)]
    elif style == "pickup":
        prof = [(-half_len, 0.92, nose_drop), (-half_len * 0.55, 1.0, 1.0), (half_len * 0.30, 1.0, 1.06),
                (half_len * 0.85, 0.99, 1.02), (half_len, 0.97, 0.98)]
    else:
        prof = [(-half_len, 0.90, nose_drop), (-half_len * 0.70, 0.98, 0.78), (-half_len * 0.30, 1.0, 0.95),
                (half_len * 0.30, 1.0, 0.98), (half_len * 0.80, 0.97, 0.88), (half_len, 0.93, 0.80)]
    for y, ws, ts in prof:
        cz = body_bottom + body_h * 0.50
        if y < -half_len * 0.6:
            cz -= body_h * 0.10 * (1 - nose_drop)
        sections.append(section(y, ws, ts, cz))
    car_body = loft("CarBody", sections, paint)
    add_body(car_body)

    # ------------------------------- Cabin ------------------------------- #
    cabin_center_y = (front_y + rear_y) * 0.5 + p["cabin_pos"] * length * 0.28
    if style == "pickup":
        cabin_center_y -= length * 0.16
    cabin_len = length * cabin_len_frac
    cabin_w = width * (0.86 if style != "sports" else 0.90)
    base_z = body_top - body_h * 0.16

    def cabin_section(y, w_scale, h_scale):
        cz = base_z + cabin_h * 0.5 * h_scale
        hw = cabin_w * 0.5 * w_scale
        hh = cabin_h * 0.5 * h_scale
        ring = []
        seg = max(radial - 4, 12)
        for i in range(seg):
            a = 2 * math.pi * i / seg
            c, s = math.cos(a), math.sin(a)
            px = math.copysign(abs(c) ** 0.55, c) * hw
            pz = math.copysign(abs(s) ** 0.55, s) * hh
            ring.append(_v(px, cabin_center_y + y, cz + pz))
        return ring

    if style == "pickup":
        cprof = [(-cabin_len * 0.5, 0.88, 0.55), (-cabin_len * 0.30, 0.97, 0.95),
                 (cabin_len * 0.32, 0.97, 1.0), (cabin_len * 0.5, 0.92, 0.80)]
    elif style == "sports":
        cprof = [(-cabin_len * 0.5, 0.80, 0.35), (-cabin_len * 0.22, 0.95, 0.85),
                 (cabin_len * 0.20, 0.96, 1.0), (cabin_len * 0.5, 0.85, 0.45)]
    elif style == "suv":
        cprof = [(-cabin_len * 0.5, 0.92, 0.72), (-cabin_len * 0.38, 0.98, 0.98),
                 (cabin_len * 0.38, 0.98, 1.0), (cabin_len * 0.5, 0.95, 0.88)]
    else:
        cprof = [(-cabin_len * 0.5, 0.82, 0.45), (-cabin_len * 0.28, 0.97, 0.92),
                 (cabin_len * 0.28, 0.96, 0.96), (cabin_len * 0.5, 0.86, 0.62)]
    cabin_rings = [cabin_section(y, ws, hs) for y, ws, hs in cprof]
    cabin = loft("Cabin", cabin_rings, glass)
    add_body(cabin)
    # Roof panel in body colour
    roof_y0 = cabin_center_y - cabin_len * 0.24
    roof_y1 = cabin_center_y + cabin_len * 0.27
    roof = box("Roof", _v(0, (roof_y0 + roof_y1) / 2, base_z + cabin_h * 0.94),
               (cabin_w * 0.84, abs(roof_y1 - roof_y0), body_h * 0.07), paint,
               bevel=body_h * 0.03, bevel_segments=bevel_seg)
    add_body(roof)
    if style == "suv" and detail >= 0.4:
        for sx in (-1, 1):
            rail = limb(f"RoofRail.{sx}", _v(sx * cabin_w * 0.36, roof_y0 + 0.1, base_z + cabin_h * 1.06),
                        _v(sx * cabin_w * 0.36, roof_y1 - 0.1, base_z + cabin_h * 1.06),
                        0.022, 0.022, chrome, seg=10)
            add_body(rail)

    # Roof cargo box (dark shell, paint-matched lid).
    if p.get("roof_box"):
        rbox_h = body_h * 0.24
        rbox_z = base_z + cabin_h * 0.94 + body_h * 0.035 + rbox_h / 2 - 0.015
        rbox_len = min(abs(roof_y1 - roof_y0) * 0.95, cabin_len * 0.62)
        rbox = box("RoofBox", _v(0, (roof_y0 + roof_y1) / 2, rbox_z),
                   (cabin_w * 0.60, rbox_len, rbox_h), dark,
                   bevel=body_h * 0.05, bevel_segments=bevel_seg)
        add_body(rbox)
        lid = box("RoofBoxLid", _v(0, (roof_y0 + roof_y1) / 2, rbox_z + rbox_h * 0.38),
                  (cabin_w * 0.62, rbox_len * 0.97, rbox_h * 0.30), paint,
                  bevel=body_h * 0.04, bevel_segments=bevel_seg)
        add_body(lid)

    # Pickup bed
    if style == "pickup":
        bed_front = cabin_center_y + cabin_len * 0.5
        bed_rear = rear_y - 0.06
        bed_w = width * 0.94
        wall_h = body_h * 0.52
        wall_z = body_top - wall_h * 0.32
        for sx in (-1, 1):
            wall = box(f"BedWall.{sx}", _v(sx * (bed_w / 2 - 0.035), (bed_front + bed_rear) / 2, wall_z),
                       (0.07, bed_rear - bed_front, wall_h), paint,
                       bevel=0.02, bevel_segments=bevel_seg)
            add_body(wall)
        tailgate = box("Tailgate", _v(0, bed_rear - 0.035, wall_z), (bed_w, 0.07, wall_h), paint,
                       bevel=0.02, bevel_segments=bevel_seg)
        add_body(tailgate)
        bed_floor = box("BedFloor", _v(0, (bed_front + bed_rear) / 2, body_top - wall_h * 0.55),
                        (bed_w - 0.1, bed_rear - bed_front, 0.05), dark)
        add_body(bed_floor)

    # --------------------------- Details --------------------------------- #
    # Front grille + bumper, rear bumper
    grille = box("Grille", _v(0, front_y - 0.015, body_bottom + body_h * 0.42),
                 (width * 0.52, 0.05, body_h * 0.30), dark, bevel=0.015, bevel_segments=bevel_seg)
    add_body(grille)
    fb = box("FrontBumper", _v(0, front_y + 0.02, body_bottom + body_h * 0.16),
             (width * 0.94, 0.14, body_h * 0.24), dark, bevel=0.03, bevel_segments=bevel_seg)
    add_body(fb)
    rb = box("RearBumper", _v(0, rear_y - 0.02, body_bottom + body_h * 0.16),
             (width * 0.94, 0.14, body_h * 0.24), dark, bevel=0.03, bevel_segments=bevel_seg)
    add_body(rb)
    # Headlights / taillights
    for sx in (-1, 1):
        hl = box(f"Headlight.{sx}", _v(sx * width * 0.33, front_y - 0.01, body_bottom + body_h * 0.55),
                 (width * 0.20, 0.05, body_h * 0.16), headlight, bevel=0.012, bevel_segments=2)
        add_body(hl)
        tl = box(f"Taillight.{sx}", _v(sx * width * 0.34, rear_y + 0.01, body_bottom + body_h * 0.58),
                 (width * 0.22, 0.05, body_h * 0.15), taillight, bevel=0.012, bevel_segments=2)
        add_body(tl)
        # Mirrors
        mirror = box(f"Mirror.{sx}", _v(sx * (width * 0.52), cabin_center_y - cabin_len * 0.42,
                                        base_z + cabin_h * 0.62),
                     (0.05, 0.11, 0.09), paint, bevel=0.015, bevel_segments=2)
        add_body(mirror)
        stalk = limb(f"MirrorStalk.{sx}", _v(sx * width * 0.46, cabin_center_y - cabin_len * 0.42,
                                             base_z + cabin_h * 0.55),
                     _v(sx * width * 0.52, cabin_center_y - cabin_len * 0.42, base_z + cabin_h * 0.60),
                     0.014, 0.014, dark, seg=8)
        add_body(stalk)
    # Spoiler
    spoiler_amt = p["spoiler"]
    if style == "sports":
        spoiler_amt = max(spoiler_amt, 0.85)
    if spoiler_amt > 0.3:
        sz = body_top + body_h * (0.10 + spoiler_amt * 0.35)
        sy = rear_y - length * 0.06
        wing = box("SpoilerWing", _v(0, sy, sz), (width * 0.92, 0.22, 0.035), dark,
                   rotation=(math.radians(8), 0, 0), bevel=0.01, bevel_segments=2)
        add_body(wing)
        for sx in (-1, 1):
            strut = box(f"SpoilerStrut.{sx}", _v(sx * width * 0.28, sy, (sz + body_top) / 2),
                        (0.045, 0.10, abs(sz - body_top) + 0.03), dark)
            add_body(strut)
    # Bull bar: chrome tube frame ahead of the grille.
    if p.get("bullbar"):
        bar_y = front_y - 0.13
        bar_r = 0.028
        bar_z0 = body_bottom + body_h * 0.05
        bar_z1 = body_bottom + body_h * 0.68
        for bx in (-width * 0.32, 0.0, width * 0.32):
            upright = limb(f"BullbarUp.{bx:+.2f}", _v(bx, bar_y, bar_z0), _v(bx, bar_y, bar_z1),
                           bar_r, bar_r, chrome, seg=10)
            add_body(upright)
        for fz in (0.30, 0.60):
            cross = limb(f"BullbarCross.{fz}", _v(-width * 0.32, bar_y, body_bottom + body_h * fz),
                         _v(width * 0.32, bar_y, body_bottom + body_h * fz),
                         bar_r, bar_r, chrome, seg=10)
            add_body(cross)
        for sx in (-1, 1):
            mount = limb(f"BullbarMount.{sx}", _v(sx * width * 0.32, bar_y, body_bottom + body_h * 0.12),
                         _v(sx * width * 0.32, front_y + 0.05, body_bottom + body_h * 0.12),
                         bar_r * 0.9, bar_r * 0.9, chrome, seg=8)
            add_body(mount)
    # Side skirts + exhaust
    if detail >= 0.4:
        for sx in (-1, 1):
            skirt = box(f"SideSkirt.{sx}", _v(sx * width * 0.485, cabin_center_y,
                                              body_bottom + body_h * 0.10),
                        (0.05, length * 0.42, body_h * 0.16), dark, bevel=0.012, bevel_segments=2)
            add_body(skirt)
        exhaust = limb("Exhaust", _v(width * 0.30, rear_y - 0.02, body_bottom + body_h * 0.10),
                       _v(width * 0.30, rear_y + 0.10, body_bottom + body_h * 0.10),
                       0.032, 0.036, chrome, seg=12)
        add_body(exhaust)

    # ------------------------------ Wheels ------------------------------- #
    wheel_x = width * 0.5 - wheel_r * 0.28
    wheelbase_front = front_y + length * 0.22
    wheelbase_rear = rear_y - length * 0.22
    wheels = []
    for wi, (wx, wy) in enumerate(((wheel_x, wheelbase_front), (-wheel_x, wheelbase_front),
                                   (wheel_x, wheelbase_rear), (-wheel_x, wheelbase_rear))):
        hub = bpy.data.objects.new(f"Wheel.{wi}", None)
        bpy.context.collection.objects.link(hub)
        hub.parent = root
        hub.location = (wx, wy, wheel_r)
        t = torus(f"Tire.{wi}", _v(wx, wy, wheel_r), wheel_r * 0.72, wheel_r * 0.30, tire,
                  rotation=(0, math.pi / 2, 0), major_seg=max(radial, 20), minor_seg=12)
        parent_object(t, hub)
        rim_c = limb(f"RimCyl.{wi}", _v(wx - wheel_r * 0.10, wy, wheel_r), _v(wx + wheel_r * 0.10, wy, wheel_r),
                     wheel_r * 0.46, wheel_r * 0.46, rim, seg=max(radial // 2 + 6, 14))
        parent_object(rim_c, hub)
        if detail >= 0.4:
            out_dir = 1 if wx > 0 else -1
            for si in range(5):
                a = 2 * math.pi * si / 5
                spoke = box(f"Spoke.{wi}.{si}",
                            _v(wx + out_dir * wheel_r * 0.12,
                               wy + math.cos(a) * wheel_r * 0.30,
                               wheel_r + math.sin(a) * wheel_r * 0.30),
                            (0.03, wheel_r * 0.16, wheel_r * 0.13), rim,
                            rotation=(a + math.pi / 2, 0, 0))
                parent_object(spoke, hub)
        wheels.append(hub)

    # ---------------------------- Animation ------------------------------ #
    clip = recipe["animation"]["clip"]
    fps = recipe["animation"]["fps"]
    durations = {"idle": (3.0, 1), "drive": (2.0, 6), "turntable": (6.0, 1)}
    duration, cycles = durations.get(clip, (3.0, 1))
    total_frames = max(int(round(duration * fps)) + 1, 2)
    # Root/object animation: create an action on the root object.
    if root.animation_data is None:
        root.animation_data_create()
    act = bpy.data.actions.new(clip)
    root.animation_data.action = act
    try:
        if getattr(act, "slots", None):
            root.animation_data.action_slot = act.slots[0]
    except Exception:
        pass
    if body_root.animation_data is None:
        body_root.animation_data_create()
    body_root.animation_data.action = act
    try:
        if getattr(act, "slots", None) and len(act.slots) > 1:
            body_root.animation_data.action_slot = act.slots[1]
    except Exception:
        pass

    for frame in range(1, total_frames + 1, 3):
        t = (frame - 1) / max(total_frames - 1, 1)
        if clip == "drive":
            for wi, hub in enumerate(wheels):
                _key(hub, frame, rot=(2 * math.pi * cycles * t, 0, 0))
            bob = 0.006 * math.sin(2 * math.pi * cycles * 2 * t)
            pitch = 0.004 * math.sin(2 * math.pi * cycles * t)
            _key(body_root, frame, loc=(0, 0, bob), rot=(pitch, 0, 0))
            _key(root, frame, loc=(0, 0, 0), rot=(0, 0, 0))
        elif clip == "turntable":
            _key(root, frame, loc=(0, 0, 0), rot=(0, 0, 2 * math.pi * t))
            _key(body_root, frame, loc=(0, 0, 0), rot=(0, 0, 0))
        else:  # idle: gentle body breathing only
            bob = 0.0025 * math.sin(2 * math.pi * t)
            _key(body_root, frame, loc=(0, 0, bob), rot=(0, 0, 0))
            _key(root, frame, loc=(0, 0, 0), rot=(0, 0, 0))
    bpy.context.scene.frame_set(1)
    return root
