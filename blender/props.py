"""Prop generators: sword, tree and rock/crystal.  These use object-level
animation on a single root empty (spin / float / sway) so exporting produces
exactly one clean glTF clip per model."""

from __future__ import annotations

import math
import random

import bpy
from mathutils import Vector

from common import (
    add_bevel,
    assign_material,
    box,
    create_mesh,
    cone_at,
    ellipsoid,
    limb,
    loft,
    make_material,
    parent_object,
    set_seed,
    torus,
    tube_along_points,
)


def _v(x, y, z):
    return Vector((float(x), float(y), float(z)))


def _root(name):
    obj = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(obj)
    return obj


def _animate_root(root, clip, fps, fn):
    """fn(t) -> (loc, rot_euler) keyframed on a single root empty."""
    durations = {"idle": 3.0, "spin": 5.0, "float": 4.0, "sway": 4.0}
    duration = durations.get(clip, 3.0)
    total = max(int(round(duration * fps)) + 1, 2)
    if root.animation_data is None:
        root.animation_data_create()
    act = bpy.data.actions.new(clip)
    root.animation_data.action = act
    try:
        if getattr(act, "slots", None) and len(act.slots):
            root.animation_data.action_slot = act.slots[0]
    except Exception:
        pass
    root.rotation_mode = "XYZ"
    for frame in range(1, total + 1, 3):
        t = (frame - 1) / max(total - 1, 1)
        loc, rot = fn(t)
        root.location = loc
        root.rotation_euler = rot
        root.keyframe_insert(data_path="location", frame=frame)
        root.keyframe_insert(data_path="rotation_euler", frame=frame)
    bpy.context.scene.frame_set(1)
    return root


# --------------------------------------------------------------------------- #
# Sword
# --------------------------------------------------------------------------- #


def build_sword(recipe, cfg):
    p = recipe["params"]
    seed = recipe["seed"]
    set_seed(seed)
    tex_size = cfg["texture"]
    radial = max(cfg["radial"] // 2, 8)

    blade_len = p["blade_length"]
    blade_w = p["blade_width"]
    curve = p["curve"]
    # Blade style presets adjust proportions (the curve slider still applies
    # on top for "curved"; "straight" ignores it, "katana-like" curve baked in).
    style = p.get("blade_style", "straight")
    if style == "curved":
        curve = max(curve, 0.55)
    elif style == "dagger":
        blade_len *= 0.45
        blade_w *= 1.45
        curve = 0.0
    else:  # straight
        curve = 0.0
    grip_len = blade_len * 0.28
    total_len = blade_len + grip_len + blade_len * 0.16
    base_z = 0.0

    blade_mat = make_material("Blade", p["blade_color"], roughness=0.24, metallic=0.95,
                              texture_kind="metal", texture_size=tex_size, seed=seed + 3)
    grip_mat = make_material("Grip", p["grip_color"], roughness=0.8, texture_kind="leather",
                             texture_size=max(tex_size // 2, 256), seed=seed + 5)
    guard_mat = make_material("Guard", "#b08d3e", roughness=0.3, metallic=0.95,
                              texture_kind="metal", texture_size=max(tex_size // 2, 256), seed=seed + 7)
    gem_mat = make_material("Gem", p["gem_color"], roughness=0.12, metallic=0.1,
                            emission=p["gem_color"], emission_strength=0.55)

    root = _root("SwordRoot")
    parts = []

    # Blade: diamond-section loft, curved via x-offset of ring centres, tip point.
    rings = []
    n_rings = 9
    for i in range(n_rings):
        tt = i / (n_rings - 1)
        z = base_z + grip_len * 0.5 + blade_len * tt
        width_t = blade_w * (1.0 - tt * 0.18)
        if tt > 0.82:
            width_t *= max(1 - (tt - 0.82) / 0.18, 0.02)
        thick = blade_w * 0.34 * (1 - tt * 0.55)
        bend_x = curve * blade_len * 0.18 * (tt ** 2)
        ring = [
            _v(bend_x, 0, z) + _v(0, 0, 0),                       # placeholder replaced below
        ]
        ring = [
            _v(bend_x + width_t * 0.5, 0, z),
            _v(bend_x, -thick * 0.5, z),
            _v(bend_x - width_t * 0.5, 0, z),
            _v(bend_x, thick * 0.5, z),
        ]
        rings.append(ring)
    blade = loft("Blade", rings, blade_mat, cap_start=True, cap_end=True)
    # Subdivide the blade along its length for a smooth curve.
    from common import add_subdiv
    add_subdiv(blade, 1)
    parts.append(blade)

    guard_z = base_z + grip_len * 0.5
    if p["guard_style"] == "round":
        guard = torus("Guard", _v(blur_x(guard_z, curve, blade_len), 0, guard_z),
                      blade_w * 1.5, blade_w * 0.20, guard_mat,
                      rotation=(0, 0, 0), major_seg=max(radial * 2, 20), minor_seg=10)
        parts.append(guard)
    elif p["guard_style"] == "gem":
        guard = box("Guard", _v(blur_x(guard_z, curve, blade_len), 0, guard_z),
                    (blade_w * 4.6, blade_w * 0.55, blade_w * 0.75), guard_mat,
                    bevel=blade_w * 0.10, bevel_segments=cfg["bevel"])
        parts.append(guard)
        gem = ellipsoid("GuardGem", _v(blur_x(guard_z, curve, blade_len), -blade_w * 0.35, guard_z),
                        (blade_w * 0.42, blade_w * 0.30, blade_w * 0.42), gem_mat, seg=14, rings=10)
        parts.append(gem)
    else:  # cross
        guard = box("Guard", _v(blur_x(guard_z, curve, blade_len), 0, guard_z),
                    (blade_w * 4.4, blade_w * 0.46, blade_w * 0.55), guard_mat,
                    bevel=blade_w * 0.09, bevel_segments=cfg["bevel"])
        parts.append(guard)
        for sx in (-1, 1):
            tip = ellipsoid(f"GuardTip.{sx}",
                            _v(blur_x(guard_z, curve, blade_len) + sx * blade_w * 2.6, 0, guard_z),
                            (blade_w * 0.22,) * 3, guard_mat, seg=12, rings=8)
            parts.append(tip)

    grip_top = guard_z
    grip_bottom = base_z
    grip = limb("Grip", _v(0, 0, grip_bottom), _v(0, 0, grip_top), blade_w * 0.30, blade_w * 0.27,
                grip_mat, seg=radial)
    parts.append(grip)
    # Grip wraps (thin tori)
    if cfg["detail"] >= 0.4:
        wraps = max(int(grip_len / (blade_w * 0.55)), 3)
        for i in range(wraps):
            tt = (i + 0.5) / wraps
            wrap = torus(f"GripWrap.{i}", _v(0, 0, grip_bottom + grip_len * tt),
                         blade_w * 0.30, blade_w * 0.045, guard_mat, major_seg=16, minor_seg=6)
            parts.append(wrap)
    pommel = ellipsoid("Pommel", _v(0, 0, grip_bottom - blade_w * 0.25),
                       (blade_w * 0.42, blade_w * 0.42, blade_w * 0.34), guard_mat, seg=16, rings=12)
    parts.append(pommel)

    center_z = base_z + total_len * 0.42
    for part in parts:
        parent_object(part, root)
        part.location = Vector(part.location)  # no-op, keep transform semantics clear
    root.location = (0, 0, 0)

    clip = recipe["animation"]["clip"]
    fps = recipe["animation"]["fps"]

    def anim(t):
        if clip == "spin":
            return (0, 0, center_z * 0 + 0.02 * math.sin(2 * math.pi * 2 * t)), (0, 0, 2 * math.pi * t)
        if clip == "float":
            return (0, 0, center_z + 0.09 * math.sin(2 * math.pi * t)), (0.12 * math.sin(2 * math.pi * t + 1.0), 0, 0.4 * math.sin(2 * math.pi * 0.5 * t))
        return (0, 0, 0.015 * math.sin(2 * math.pi * t)), (0.03 * math.sin(2 * math.pi * t), 0, 0.05 * math.sin(2 * math.pi * t + 0.7))

    # Root origin at sword base: float around its centre height instead.
    if clip == "float":
        def anim2(t):
            loc, rot = anim(t)
            return loc, rot
        _animate_root(root, clip, fps, anim2)
    else:
        _animate_root(root, clip, fps, anim)
    return root


def blur_x(z, curve, blade_len):
    # Rings at the guard have ~zero curve offset (curve grows toward the tip).
    return 0.0


# --------------------------------------------------------------------------- #
# Tree
# --------------------------------------------------------------------------- #


def build_tree(recipe, cfg):
    p = recipe["params"]
    seed = recipe["seed"]
    rng = set_seed(seed)
    tex_size = cfg["texture"]
    radial = max(cfg["radial"] // 2, 8)
    style = p["style"]
    height = p["height"]

    bark = make_material("Bark", "#6b4a2f", roughness=0.9, texture_kind="bark",
                         texture_size=tex_size, seed=seed + 3)
    leaf1 = make_material("LeavesA", p["leaf_color"], roughness=0.75, texture_kind="leaf",
                          texture_size=tex_size, seed=seed + 7, texture_color2=p["leaf_color_2"])
    leaf2 = make_material("LeavesB", p["leaf_color_2"], roughness=0.75, texture_kind="leaf",
                          texture_size=tex_size, seed=seed + 11, texture_color2=p["leaf_color"])
    if style == "cherry":
        leaf1 = make_material("BlossomA", "#e8a7bf", roughness=0.7, texture_kind="leaf",
                              texture_size=tex_size, seed=seed + 7, texture_color2="#f4c9d8")
        leaf2 = make_material("BlossomB", "#d98aa9", roughness=0.7, texture_kind="leaf",
                              texture_size=tex_size, seed=seed + 11, texture_color2="#e8a7bf")
    elif style == "autumn":
        leaf1 = make_material("LeavesA", "#d06a26", roughness=0.75, texture_kind="leaf",
                              texture_size=tex_size, seed=seed + 7, texture_color2="#e09a35")
        leaf2 = make_material("LeavesB", "#b03c22", roughness=0.75, texture_kind="leaf",
                              texture_size=tex_size, seed=seed + 11, texture_color2="#d06a26")
    elif style == "pine":
        pine = make_material("PineNeedles", "#2d4d2a", roughness=0.85, texture_kind="leaf",
                             texture_size=tex_size, seed=seed + 7, texture_color2="#3d6538")
        leaf1 = leaf2 = pine

    root = _root("TreeRoot")
    parts = []
    trunk_r = 0.045 * height * p["trunk_thickness"]
    tips = []

    if style == "pine":
        trunk = limb("Trunk", _v(0, 0, 0), _v(0, 0, height * 0.55), trunk_r, trunk_r * 0.45, bark, seg=radial)
        parts.append(trunk)
        layers = 4
        for i in range(layers):
            tt = i / max(layers - 1, 1)
            z = height * (0.42 + tt * 0.52)
            r = height * 0.30 * (1 - tt * 0.72)
            cone = cone_at(f"PineLayer.{i}", _v(0, 0, z), _v(0, 0, 1), height * 0.30, r, leaf1, seg=max(radial, 14))
            # Cone along +Z from limb radius->tip: flatten slightly
            parts.append(cone)
    else:
        # Recursive branches
        def branch(start, direction, length, radius, depth, idx):
            end = start + direction * length
            seg = limb(f"Branch.{idx}", start, end, radius, radius * 0.62, bark, seg=max(radial - 2, 8))
            parts.append(seg)
            idx += 1
            if depth <= 0 or radius < height * 0.006:
                tips.append(end)
                return idx
            n_child = 2 if depth > 1 else rng.randint(1, 2)
            for _ in range(n_child):
                spread = rng.uniform(0.35, 0.85)
                yaw = rng.uniform(0, 2 * math.pi)
                nd = Vector((math.cos(yaw) * spread, math.sin(yaw) * spread, rng.uniform(0.55, 1.0))).normalized()
                blended = (direction * 0.55 + nd).normalized()
                idx = branch(end, blended, length * rng.uniform(0.62, 0.8), radius * 0.62, depth - 1, idx)
            tips.append(end)
            return idx

        trunk_len = height * (0.42 if style != "cherry" else 0.36)
        mid = _v(rng.uniform(-0.03, 0.03) * height, 0, trunk_len)
        trunk = limb("Trunk", _v(0, 0, -height * 0.02), mid, trunk_r, trunk_r * 0.70, bark, seg=radial, bulge=0.10)
        parts.append(trunk)
        n_branches = max(p["branches"], 2)
        idx = 0
        for i in range(n_branches):
            yaw = 2 * math.pi * i / n_branches + rng.uniform(-0.3, 0.3)
            spread = rng.uniform(0.45, 0.9)
            direction = Vector((math.cos(yaw) * spread, math.sin(yaw) * spread, rng.uniform(0.7, 1.15))).normalized()
            start = mid.lerp(_v(0, 0, 0), rng.uniform(0.0, 0.25))
            idx = branch(start, direction, height * rng.uniform(0.30, 0.42), trunk_r * 0.55, 2, idx)
        # Foliage clusters at tips + upper branch points
        density = 0.5 + p["foliage_density"]
        cluster_r = height * 0.105 * density
        for ti, tip in enumerate(tips):
            if rng.random() < 0.25 and ti % 3 == 0:
                continue
            r = cluster_r * rng.uniform(0.75, 1.25)
            mat = leaf1 if (ti % 2 == 0) else leaf2
            blob = ellipsoid(f"Foliage.{ti}", tip + _v(rng.uniform(-0.04, 0.04) * height, rng.uniform(-0.04, 0.04) * height, r * 0.25),
                             (r, r * rng.uniform(0.8, 1.05), r * 0.85), mat,
                             seg=max(radial, 12), rings=max(radial // 2, 8),
                             noise_amp=0.30, seed=seed + ti * 17)
            parts.append(blob)
        # Crown top cluster
        top = _v(0, 0, height * rng.uniform(0.92, 1.0))
        crown = ellipsoid("Crown", top, (cluster_r * 0.95, cluster_r * 0.9, cluster_r * 0.8), leaf1,
                          seg=max(radial, 12), rings=max(radial // 2, 8), noise_amp=0.28, seed=seed + 99)
        parts.append(crown)

    for part in parts:
        parent_object(part, root)

    clip = recipe["animation"]["clip"]
    fps = recipe["animation"]["fps"]

    def anim(t):
        if clip == "sway":
            return (0, 0, 0), (0.035 * math.sin(2 * math.pi * t), 0.025 * math.sin(2 * math.pi * t + 1.3), 0)
        if clip == "spin":
            return (0, 0, 0), (0, 0, 2 * math.pi * t)
        return (0, 0, 0), (0.008 * math.sin(2 * math.pi * t), 0, 0)

    _animate_root(root, clip, fps, anim)
    return root


# --------------------------------------------------------------------------- #
# Rock / crystal
# --------------------------------------------------------------------------- #


def build_rock(recipe, cfg):
    p = recipe["params"]
    seed = recipe["seed"]
    rng = set_seed(seed)
    tex_size = cfg["texture"]
    radial = cfg["radial"]
    size = p["size"]
    jagged = p["jagged"]

    rock_mat = make_material("Rock", p["color"], roughness=0.92, texture_kind="rock",
                             texture_size=tex_size, seed=seed + 3, make_normal=tex_size >= 1024)
    crystal_mat = make_material("Crystal", p["crystal_color"], roughness=0.16, metallic=0.05,
                                alpha=0.9, emission=p["crystal_color"], emission_strength=0.35)

    root = _root("RockRoot")
    parts = []

    def rock_blob(name, center, r, squash_z=0.78):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=int(3 + cfg.get('subdiv', 1)), radius=r, location=tuple(center))
        obj = bpy.context.active_object
        obj.name = name
        for v in obj.data.vertices:
            d = Vector(v.co).normalized() if v.co.length > 1e-6 else Vector((0, 0, 1))
            from common import _dir_noise
            broad = _dir_noise(d, seed + int(center.x * 10) + int(center.z * 7))
            fine = math.sin(d.x * 12.0 + seed) * math.sin(d.y * 11.0 - seed * 0.7) * math.sin(d.z * 13.0 + seed * 1.3)
            factor = 1.0 + jagged * (0.52 * broad + 0.26 * fine)
            v.co = Vector((v.co.x, v.co.y, v.co.z * squash_z)) * factor
        # Flat shading: faceted = rocky. Smooth shading makes it a potato.
        for _poly in obj.data.polygons:
            _poly.use_smooth = False
        assign_material(obj, rock_mat)
        return obj

    def crystal(name, base, direction, length, radius):
        direction = Vector(direction).normalized()
        tip = Vector(base) + direction * length
        # Hexagonal prism from base-> shoulder, then pyramid to tip.
        rings_pts = []
        seg = 6
        # Frame around direction
        helper = Vector((1, 0, 0)) if abs(direction.x) < 0.9 else Vector((0, 1, 0))
        n1 = direction.cross(helper).normalized()
        n2 = direction.cross(n1).normalized()
        for tt, rr in ((0.0, radius * 0.82), (0.18, radius), (0.62, radius * 0.92), (0.78, radius * 0.55)):
            c = Vector(base).lerp(tip, tt)
            ring = [c + (n1 * math.cos(2 * math.pi * k / seg) + n2 * math.sin(2 * math.pi * k / seg)) * rr for k in range(seg)]
            rings_pts.append(ring)
        rings_pts.append([tip])
        obj = loft(name, rings_pts[:-1], crystal_mat, cap_start=True, cap_end=False)
        # Add tip fan manually.
        from common import create_mesh as _cm  # not used; tip via cone instead
        tip_cone = cone_at(name + "Tip", Vector(base).lerp(tip, 0.78), direction, length * 0.22, radius * 0.55, crystal_mat, seg=6)
        return [obj, tip_cone]

    if p["type"] == "rock":
        main = rock_blob("RockMain", _v(0, 0, size * 0.42), size * 0.72)
        parts.append(main)
        if cfg["detail"] >= 0.4:
            for i in range(3):
                off = _v(rng.uniform(-0.6, 0.6) * size, rng.uniform(-0.5, 0.5) * size, size * 0.16)
                parts.append(rock_blob(f"RockShard.{i}", off, size * rng.uniform(0.22, 0.38), squash_z=0.65))
        # Flat-ish bottom sits near z=0: main centre z .42s radius .72*.78=.56s -> bottom below 0; lift root later via geometry offset in anim (static okballs half-buried)
    elif p["type"] == "crystal":
        parts.extend(crystal("CrystalMain", _v(0, 0, 0), _v(0.12, 0, 1.0), size * 1.5, size * 0.30))
    else:  # cluster
        base_rock = rock_blob("BaseRock", _v(0, 0, size * 0.18), size * 0.62, squash_z=0.55)
        parts.append(base_rock)
        specs = [(0.0, 0.0, _v(0.05, 0, 1), 1.15, 0.30), (-0.38, 0.10, _v(-0.45, 0.1, 1), 0.8, 0.22),
                 (0.40, -0.08, _v(0.5, -0.1, 1), 0.7, 0.20), (0.08, 0.42, _v(0.1, 0.5, 1), 0.55, 0.16),
                 (-0.15, -0.38, _v(-0.2, -0.45, 1), 0.5, 0.15)]
        count = 3 + int(cfg["detail"] * 2) + (1 if jagged > 0.6 else 0)
        for i, (ox, oy, direction, lf, rf) in enumerate(specs[:count]):
            parts.extend(crystal(f"Crystal.{i}", _v(ox * size, oy * size, size * 0.30),
                                 direction, size * lf, size * rf))

    for part in parts:
        parent_object(part, root)

    clip = recipe["animation"]["clip"]
    fps = recipe["animation"]["fps"]
    lift = size * 0.35

    def anim(t):
        if clip == "spin":
            return (0, 0, lift), (0, 0, 2 * math.pi * t)
        if clip == "float":
            return (0, 0, lift + size * 0.10 * math.sin(2 * math.pi * t)), (0.10 * math.sin(2 * math.pi * t + 0.8), 0.06 * math.sin(2 * math.pi * t), 0.3 * math.sin(2 * math.pi * 0.5 * t))
        return (0, 0, 0), (0, 0, 0)

    _animate_root(root, clip, fps, anim)
    return root


# --------------------------------------------------------------------------- #
# Shield
# --------------------------------------------------------------------------- #


def _shield_outline(shape, n=36):
    """Unit outline points (x, z) of the shield plate, sampled by angle."""
    if shape == "round":
        return [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i in range(n)]
    half = {
        "heater": [(0.0, 0.78), (0.45, 0.78), (0.82, 0.72), (0.97, 0.45), (1.0, 0.1),
                    (0.94, -0.25), (0.78, -0.6), (0.52, -0.9), (0.24, -1.08), (0.0, -1.16)],
        "kite": [(0.0, 0.85), (0.4, 0.82), (0.68, 0.62), (0.8, 0.3), (0.78, -0.05),
                  (0.62, -0.5), (0.38, -0.92), (0.16, -1.2), (0.0, -1.32)],
        "tower": [(0.0, 0.92), (0.5, 0.95), (0.74, 0.88), (0.8, 0.6), (0.8, -0.55),
                  (0.66, -0.85), (0.3, -1.0), (0.0, -1.04)],
    }[shape]
    poly = half + [(-x, z) for x, z in reversed(half[1:-1])]
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        dx, dz = math.cos(a), math.sin(a)
        best = None
        for j in range(len(poly)):
            x1, z1 = poly[j]
            x2, z2 = poly[(j + 1) % len(poly)]
            ex, ez = x2 - x1, z2 - z1
            det = dx * (-ez) - dz * (-ex)
            if abs(det) < 1e-9:
                continue
            tt = (x1 * (-ez) - z1 * (-ex)) / det
            uu = (dx * z1 - dz * x1) / det
            if tt > 0 and 0.0 <= uu <= 1.0 and (best is None or tt < best):
                best = tt
        r = best if best is not None else 1.0
        pts.append((dx * r, dz * r))
    return pts


def build_shield(recipe, cfg):
    p = recipe["params"]
    seed = recipe["seed"]
    set_seed(seed)
    tex_size = cfg["texture"]
    radial = max(cfg["radial"], 20)

    R = p["size"]
    curv = p["curvature"]
    outline = _shield_outline(p["shape"], n=36)
    min_z = min(z for _, z in outline)
    cz = -min_z * R + 0.02

    face_mat = make_material("ShieldFace", p["face_color"], roughness=0.38, metallic=0.85,
                             texture_kind="metal", texture_size=tex_size, seed=seed + 3,
                             make_normal=tex_size >= 1024)
    rim_mat = make_material("ShieldRim", p["rim_color"], roughness=0.3, metallic=0.92,
                            texture_kind="metal", texture_size=max(tex_size // 2, 256), seed=seed + 5)
    emblem_mat = make_material("ShieldEmblem", p["emblem_color"], roughness=0.45, metallic=0.55,
                               texture_kind="metal", texture_size=max(tex_size // 2, 256), seed=seed + 7)
    leather_mat = make_material("ShieldBack", "#4a3220", roughness=0.85, texture_kind="leather",
                                texture_size=max(tex_size // 2, 256), seed=seed + 9)

    def bulge(tt):
        return -curv * 0.16 * R * (1.0 - tt * tt)

    rings_t = (0.25, 0.5, 0.75, 0.9, 1.0)
    thick = 0.035 * R
    verts, faces, uvs = [], [], []
    def add_vert(x, y, z):
        verts.append((x, y, z))
        uvs.append((x / (2.4 * R) + 0.5, z / (2.6 * R) + 0.42))
        return len(verts) - 1

    n = len(outline)
    # Front grid: centre + rings. Front faces -Y.
    front_centre = add_vert(0, bulge(0.0), cz)
    front_rings = []
    for tt in rings_t:
        ring = [add_vert(x * tt * R, bulge(tt), cz + z * tt * R) for x, z in outline]
        front_rings.append(ring)
    for i in range(n):
        faces.append((front_centre, front_rings[0][i], front_rings[0][(i + 1) % n]))
    for j in range(len(rings_t) - 1):
        for i in range(n):
            a = front_rings[j][i]
            faces.append((a, front_rings[j + 1][i], front_rings[j + 1][(i + 1) % n], front_rings[j][(i + 1) % n]))
    # Back grid (flat plate), reversed winding.
    back_centre = add_vert(0, thick, cz)
    back_rings = []
    for tt in rings_t:
        ring = [add_vert(x * tt * R, thick, cz + z * tt * R) for x, z in outline]
        back_rings.append(ring)
    for i in range(n):
        faces.append((back_centre, back_rings[0][(i + 1) % n], back_rings[0][i]))
    for j in range(len(rings_t) - 1):
        for i in range(n):
            a = back_rings[j][i]
            faces.append((a, back_rings[j][(i + 1) % n], back_rings[j + 1][(i + 1) % n], back_rings[j + 1][i]))
    # Side wall between the outline rings.
    for i in range(n):
        f0 = front_rings[-1][i]
        f1 = front_rings[-1][(i + 1) % n]
        b0 = back_rings[-1][i]
        b1 = back_rings[-1][(i + 1) % n]
        faces.append((f0, b0, b1, f1))

    root = _root("ShieldRoot")
    parts = []
    plate = create_mesh("ShieldPlate", verts, faces, uvs, face_mat, smooth=True)
    parts.append(plate)

    # Rim band: outer ring strip sitting just proud of the face.
    rverts, rfaces, ruvs = [], [], []
    def r_vert(x, y, z):
        rverts.append((x, y, z))
        ruvs.append((x / (2.4 * R) + 0.5, z / (2.6 * R) + 0.42))
        return len(rverts) - 1
    rim_rings = []
    for tt in (0.9, 1.0):
        rim_rings.append([r_vert(x * tt * R, bulge(tt) - 0.007, cz + z * tt * R) for x, z in outline])
    for i in range(n):
        rfaces.append((rim_rings[0][i], rim_rings[1][i], rim_rings[1][(i + 1) % n], rim_rings[0][(i + 1) % n]))
    rim = create_mesh("ShieldRimBand", rverts, rfaces, ruvs, rim_mat, smooth=True)
    parts.append(rim)

    y0 = bulge(0.0)
    if p["emblem"] == "cross":
        parts.append(box("EmblemV", _v(0, y0 + 0.004, cz), (0.17 * R, 0.016, 0.92 * R), emblem_mat, bevel=0.002))
        parts.append(box("EmblemH", _v(0, y0 + 0.004, cz + 0.12 * R), (0.66 * R, 0.016, 0.17 * R), emblem_mat, bevel=0.002))
    elif p["emblem"] == "stripe":
        parts.append(box("EmblemStripe", _v(0, y0 + 0.004, cz), (1.55 * R, 0.016, 0.24 * R), emblem_mat, bevel=0.002))
    elif p["emblem"] == "disc":
        parts.append(ellipsoid("EmblemDisc", _v(0, y0 + 0.004, cz), (0.3 * R, 0.012, 0.3 * R), emblem_mat, seg=20, rings=10))

    if p["boss"] == "dome":
        parts.append(ellipsoid("Boss", _v(0, y0 - 0.01, cz), (0.23 * R, 0.10 * R, 0.23 * R), rim_mat, seg=18, rings=12))
    elif p["boss"] == "spike":
        parts.append(cone_at("BossSpike", _v(0, y0, cz), _v(0, -1, 0), 0.34 * R, 0.085 * R, rim_mat, seg=14))

    # Back grip.
    parts.append(box("BackGrip", _v(0, thick + 0.02, cz), (0.55 * R, 0.045, 0.09 * R), leather_mat, bevel=0.004))

    for part in parts:
        parent_object(part, root)
    root.location = (0, 0, 0)

    clip = recipe["animation"]["clip"]
    fps = recipe["animation"]["fps"]
    center_z = cz

    def anim(t):
        if clip == "spin":
            return (0, 0, 0.02 * math.sin(2 * math.pi * 2 * t)), (0, 0, 2 * math.pi * t)
        if clip == "float":
            return (0, 0, center_z * 0.0 + 0.09 * math.sin(2 * math.pi * t)), (0.12 * math.sin(2 * math.pi * t + 1.0), 0, 0.4 * math.sin(2 * math.pi * 0.5 * t))
        return (0, 0, 0.015 * math.sin(2 * math.pi * t)), (0.03 * math.sin(2 * math.pi * t), 0, 0.05 * math.sin(2 * math.pi * t + 0.7))

    _animate_root(root, clip, fps, anim)
    return root


def build(recipe, cfg):
    gen = recipe["generator"]
    if gen == "sword":
        return build_sword(recipe, cfg)
    if gen == "tree":
        return build_tree(recipe, cfg)
    if gen == "shield":
        return build_shield(recipe, cfg)
    return build_rock(recipe, cfg)
