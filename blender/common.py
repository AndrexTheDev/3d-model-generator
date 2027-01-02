"""Shared building blocks for all procedural generators.

Everything here is written against the ``bpy`` API available in Blender 4.2+
(including 4.5 LTS, the version pinned in CI) and also runs under the ``bpy``
PyPI module for local testing.  Conventions used everywhere:

* Blender units are meters, **Z is up**, characters/creatures/cars face **-Y**
  (the Blender "front" direction; the glTF exporter turns that into +Z, so
  models face the viewer in three.js / most game engines).
* Skinned meshes have all transforms applied (origin at the armature origin,
  vertices in armature space) before weights are painted.  Weights are
  computed *analytically* from distance to bone segments for reproducibility.
* Modifiers (Subdivision / Bevel) stay live in the .blend file and are applied
  by the glTF exporter (``export_apply=True``), which preserves skinning.
"""

from __future__ import annotations

import math
import os
import random

import bpy
import numpy as np
from mathutils import Vector

# --------------------------------------------------------------------------- #
# Basics
# --------------------------------------------------------------------------- #


def set_seed(seed):
    random.seed(seed)
    np.random.seed(seed % (2**32))
    return random.Random(seed)


def hex_to_rgba(value, alpha=1.0):
    value = str(value or "#888888").lstrip("#")
    if len(value) != 6:
        value = "888888"
    r, g, b = (int(value[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
    return (r, g, b, alpha)


def clamp01(x):
    return max(0.0, min(1.0, x))


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(x):
    x = clamp01(x)
    return x * x * (3.0 - 2.0 * x)


# --------------------------------------------------------------------------- #
# Procedural PBR textures (generated with numpy, packed into the .blend/GLB)
# --------------------------------------------------------------------------- #


def _resize2d(src, h, w):
    """Bilinear resize of a 2-D array to (h, w) — used for value-noise octaves."""
    sh, sw = src.shape
    if sh == h and sw == w:
        return src.astype(np.float32)
    ys = np.linspace(0, sh - 1, h).astype(np.float32)
    xs = np.linspace(0, sw - 1, w).astype(np.float32)
    y0 = np.floor(ys).astype(np.int32)
    x0 = np.floor(xs).astype(np.int32)
    y1 = np.minimum(y0 + 1, sh - 1)
    x1 = np.minimum(x0 + 1, sw - 1)
    wy = (ys - y0)[:, None]
    wx = (xs - x0)[None, :]
    top = src[np.ix_(y0, x0)] * (1 - wx) + src[np.ix_(y0, x1)] * wx
    bot = src[np.ix_(y1, x0)] * (1 - wx) + src[np.ix_(y1, x1)] * wx
    return (top * (1 - wy) + bot * wy).astype(np.float32)


def fractal_noise(size, seed, octaves=4, base_grid=4):
    rng = np.random.default_rng(seed & 0xFFFFFFFF)
    total = np.zeros((size, size), dtype=np.float32)
    amp_sum = 0.0
    amp = 1.0
    for i in range(octaves):
        grid = max(2, base_grid << i)
        layer = _resize2d(rng.random((grid, grid), dtype=np.float32), size, size)
        total += layer * amp
        amp_sum += amp
        amp *= 0.55
    return total / max(amp_sum, 1e-6)


def _texture_array(size, base_rgb, base2_rgb, kind, seed, rng):
    """Return an (H, W, 3) float32 array containing the albedo pattern."""
    base = np.asarray(base_rgb, dtype=np.float32)
    if kind == "skin":
        n = fractal_noise(size, seed, octaves=4, base_grid=5)
        blotch = fractal_noise(size, seed + 7, octaves=2, base_grid=3)
        img = base[None, None, :] * (0.90 + 0.18 * n)[..., None]
        img *= (1.0 - 0.10 * blotch)[..., None] * np.array([1.0, 0.97, 0.95], np.float32)
        # Sparse freckles / pores.
        freck = (rng.random((size, size), dtype=np.float32) > 0.9982).astype(np.float32)
        freck = _resize2d(freck, size, size)
        img *= (1.0 - 0.35 * np.clip(freck * 3.0, 0, 1))[..., None]
        return np.clip(img, 0, 1).astype(np.float32)
    if kind in ("fabric", "leather"):
        n = fractal_noise(size, seed, octaves=3, base_grid=6)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        freq = 90.0 if kind == "fabric" else 26.0
        weave = 0.5 + 0.5 * np.sin(xx * freq / max(size, 1) * 6.2831) * np.sin(yy * freq / max(size, 1) * 6.2831)
        amp = 0.10 if kind == "fabric" else 0.22
        img = base[None, None, :] * (1.0 - amp + amp * weave * 0.6 + 0.16 * n)[..., None]
        return np.clip(img, 0, 1).astype(np.float32)
    if kind == "metal":
        streak = _resize2d(rng.random((6, size), dtype=np.float32), size, size)
        n = fractal_noise(size, seed, octaves=3, base_grid=8)
        img = base[None, None, :] * (0.88 + 0.20 * streak + 0.08 * n)[..., None]
        return np.clip(img, 0, 1).astype(np.float32)
    if kind == "bark":
        n = fractal_noise(size, seed, octaves=5, base_grid=5)
        streak = _resize2d(rng.random((size, 10), dtype=np.float32), size, size)
        v = np.clip(0.55 * n + 0.45 * streak, 0, 1)
        low = base * 0.45
        img = low[None, None, :] + (base - low)[None, None, :] * v[..., None]
        return np.clip(img, 0, 1).astype(np.float32)
    if kind == "rock":
        n = fractal_noise(size, seed, octaves=5, base_grid=4)
        spk = rng.random((size, size), dtype=np.float32) * 0.18
        v = np.clip(0.6 + 0.7 * (n - 0.5) + spk - 0.09, 0, 1)
        low = base * 0.55
        img = low[None, None, :] + (base - low)[None, None, :] * (v[..., None] * 1.4)
        return np.clip(img, 0, 1).astype(np.float32)
    if kind == "leaf" and base2_rgb is not None:
        n = fractal_noise(size, seed, octaves=4, base_grid=5)
        leaf_n = fractal_noise(size, seed + 31, octaves=3, base_grid=12)
        t = np.clip(n * 0.7 + leaf_n * 0.3, 0, 1)[..., None]
        img = np.asarray(base2_rgb, np.float32)[None, None, :] * (1 - t) + base[None, None, :] * t
        img *= (0.85 + 0.3 * leaf_n)[..., None]
        return np.clip(img, 0, 1).astype(np.float32)
    # Generic subtle noise.
    n = fractal_noise(size, seed, octaves=4, base_grid=5)
    return np.clip(base[None, None, :] * (0.88 + 0.24 * n)[..., None], 0, 1).astype(np.float32)


def _array_to_image(name, rgb_array, colorspace=None):
    h, w = rgb_array.shape[0], rgb_array.shape[1]
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[..., :3] = rgb_array
    img = bpy.data.images.new(name, width=w, height=h, alpha=False, float_buffer=False)
    # Set the colorspace BEFORE writing pixels: changing it afterwards makes
    # Blender re-convert (and zero) the buffer on some versions.
    if colorspace:
        try:
            img.colorspace_settings.name = colorspace
        except Exception:
            pass
    # Blender expects the bottom row first.
    img.pixels.foreach_set(np.flipud(rgba).ravel().tolist())
    img.update()
    return img


def _set_input(node, names, value):
    for name in names:
        if name in node.inputs:
            node.inputs[name].default_value = value
            return True
    return False


def make_material(
    name,
    base_color,
    roughness=0.7,
    metallic=0.0,
    emission=None,
    emission_strength=1.0,
    alpha=1.0,
    texture_kind=None,
    texture_size=0,
    seed=1,
    texture_color2=None,
    make_roughness=False,
    make_normal=False,
):
    """Create a Principled-BSDF material whose textures survive glTF export."""
    rgba = hex_to_rgba(base_color, alpha) if isinstance(base_color, str) else tuple(base_color)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = rgba
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    principled = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if principled is None:
        principled = nodes.new("ShaderNodeBsdfPrincipled")
    rng = np.random.default_rng((seed * 7919 + 13) & 0xFFFFFFFF)

    albedo_img = None
    if texture_kind and texture_size and int(texture_size) >= 64:
        size = int(texture_size)
        base2 = hex_to_rgba(texture_color2)[:3] if isinstance(texture_color2, str) else texture_color2
        arr = _texture_array(size, rgba[:3], base2, texture_kind, seed, rng)
        albedo_img = _array_to_image(f"{name}_albedo", arr)
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = albedo_img
        tex.location = (-420, 200)
        links.new(tex.outputs["Color"], principled.inputs["Base Color"])
        _set_input(principled, ["Alpha"], alpha)
        if make_roughness:
            n = fractal_noise(size, seed + 101, octaves=3, base_grid=6)
            rough_arr = np.clip(roughness * (0.82 + 0.36 * n), 0.03, 1.0)
            rough_rgb = np.repeat(rough_arr[..., None], 3, axis=2).astype(np.float32)
            rough_img = _array_to_image(f"{name}_rough", rough_rgb, colorspace="Non-Color")
            rtex = nodes.new("ShaderNodeTexImage")
            rtex.image = rough_img
            rtex.location = (-420, -60)
            links.new(rtex.outputs["Color"], principled.inputs["Roughness"])
        if make_normal:
            height = fractal_noise(size, seed + 202, octaves=4, base_grid=6) * 2.0 - 1.0
            gx = np.gradient(height, axis=1)
            gy = np.gradient(height, axis=0)
            strength = 1.4
            norm = np.stack([-gx * strength, gy * strength, np.ones_like(gx)], axis=2)
            norm /= np.maximum(np.linalg.norm(norm, axis=2, keepdims=True), 1e-6)
            nrm_rgb = (norm * 0.5 + 0.5).astype(np.float32)
            nrm_img = _array_to_image(f"{name}_normal", nrm_rgb, colorspace="Non-Color")
            ntex = nodes.new("ShaderNodeTexImage")
            ntex.image = nrm_img
            nmap = nodes.new("ShaderNodeNormalMap")
            nmap.inputs["Strength"].default_value = 0.7
            nmap.location = (-200, -260)
            links.new(ntex.outputs["Color"], nmap.inputs["Color"])
            links.new(nmap.outputs["Normal"], principled.inputs["Normal"])
    else:
        _set_input(principled, ["Base Color"], rgba)
        _set_input(principled, ["Alpha"], alpha)

    _set_input(principled, ["Metallic"], metallic)
    if not make_roughness:
        _set_input(principled, ["Roughness"], roughness)
    if emission is not None:
        ergb = hex_to_rgba(emission) if isinstance(emission, str) else tuple(emission)
        _set_input(principled, ["Emission Color", "Emission"], ergb[:3] + (1.0,))
        _set_input(principled, ["Emission Strength"], emission_strength)
    if alpha < 1.0:
        # Eevee/Next transparency + double-sided (needed for skirts, hair sheets).
        try:
            mat.surface_render_method = "DITHERED"
        except Exception:
            pass
        try:
            mat.blend_method = "BLEND"
        except Exception:
            pass
    try:
        mat.use_backface_culling = False
    except Exception:
        pass
    return mat


# --------------------------------------------------------------------------- #
# Low-level object helpers
# --------------------------------------------------------------------------- #


def _activate(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def apply_all_transforms(obj):
    _activate(obj)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return obj


def set_smooth(obj):
    if obj.type == "MESH":
        for poly in obj.data.polygons:
            poly.use_smooth = True
    return obj


def add_subdiv(obj, levels):
    if levels and levels > 0:
        mod = obj.modifiers.new("Subdiv", "SUBSURF")
        mod.levels = int(levels)
        mod.render_levels = int(levels)
    return obj


def add_bevel(obj, width, segments=2):
    if width and width > 0:
        mod = obj.modifiers.new("Bevel", "BEVEL")
        mod.width = float(width)
        mod.segments = int(segments)
        mod.limit_method = "ANGLE"
    return obj


def assign_material(obj, mat):
    if mat is not None and obj.type == "MESH":
        obj.data.materials.append(mat)
    return obj


def create_mesh(name, verts, faces, uvs=None, mat=None, smooth=True):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], faces)
    mesh.update()
    if uvs:
        layer = mesh.uv_layers.new(name="UVMap")
        # faces may be quads; uv list is per-loop.
        loop_uv = []
        for face in faces:
            for idx, vi in enumerate(face):
                loop_uv.append(uvs[vi] if len(uvs) else (0.0, 0.0))
        layer.data.foreach_set("uv", [c for pair in loop_uv for c in pair])
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    assign_material(obj, mat)
    if smooth:
        set_smooth(obj)
    return obj


def loft(name, rings, mat=None, cap_start=True, cap_end=True, smooth=True):
    """Connect equal-length point rings into a tube/loft. Rings: list of Vector lists."""
    if not rings or len(rings[0]) < 3:
        raise ValueError("loft needs at least one ring with 3+ points")
    verts = []
    uvs = []
    n = len(rings[0])
    for j, ring in enumerate(rings):
        v_coord = j / max(len(rings) - 1, 1)
        for i, p in enumerate(ring):
            verts.append(Vector(p))
            uvs.append((i / n, v_coord))
    faces = []
    for j in range(len(rings) - 1):
        for i in range(n):
            a = j * n + i
            b = j * n + (i + 1) % n
            c = (j + 1) * n + (i + 1) % n
            d = (j + 1) * n + i
            faces.append((a, b, c, d))
    if cap_start:
        center = sum(rings[0], Vector((0, 0, 0))) / n
        ci = len(verts)
        verts.append(center)
        uvs.append((0.5, 0.0))
        for i in range(n):
            faces.append((ci, (i + 1) % n, i))
    if cap_end:
        last = rings[-1]
        center = sum(last, Vector((0, 0, 0))) / n
        ci = len(verts)
        verts.append(center)
        uvs.append((0.5, 1.0))
        base = (len(rings) - 1) * n
        for i in range(n):
            faces.append((ci, base + i, base + (i + 1) % n))
    return create_mesh(name, verts, faces, uvs, mat, smooth=smooth)


def ellipse_ring(center, rx, ry, seg, rot_z=0.0):
    pts = []
    cz = Vector(center)
    for i in range(seg):
        a = 2 * math.pi * i / seg
        p = Vector((math.cos(a) * rx, math.sin(a) * ry, 0.0))
        if rot_z:
            p.rotate(_z_axis(), rot_z) if False else None
            ca, sa = math.cos(rot_z), math.sin(rot_z)
            p = Vector((p.x * ca - p.y * sa, p.x * sa + p.y * ca, 0.0))
        pts.append(cz + p)
    return pts


def _z_axis():
    return Vector((0, 0, 1))


def tube_along_points(name, points, radii, mat=None, seg=10, cap_start=True, cap_end=True):
    pts = [Vector(p) for p in points]
    if isinstance(radii, (int, float)):
        radii = [float(radii)] * len(pts)
    # Densify: insert interpolated rings so Subdivision does not collapse
    # long spans between sparse control points.
    if len(pts) > 1:
        exp_pts, exp_radii = [], []
        for i in range(len(pts) - 1):
            for j in range(3):
                tt = j / 3.0
                exp_pts.append(pts[i].lerp(pts[i + 1], tt))
                exp_radii.append(radii[i] + (radii[i + 1] - radii[i]) * tt)
        exp_pts.append(pts[-1])
        exp_radii.append(radii[-1])
        pts, radii = exp_pts, exp_radii
    tangents = []
    for i, p in enumerate(pts):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == len(pts) - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(t.normalized())
    # Initial normal perpendicular to first tangent.
    seed_vec = Vector((0, 0, 1)) if abs(tangents[0].z) < 0.9 else Vector((1, 0, 0))
    normal = (seed_vec - tangents[0] * seed_vec.dot(tangents[0])).normalized()
    rings = []
    for i, p in enumerate(pts):
        t = tangents[i]
        normal = (normal - t * normal.dot(t)).normalized()
        binormal = t.cross(normal)
        ring = []
        for k in range(seg):
            a = 2 * math.pi * k / seg
            ring.append(p + (normal * math.cos(a) + binormal * math.sin(a)) * radii[i])
        rings.append(ring)
    return loft(name, rings, mat, cap_start=cap_start, cap_end=cap_end, smooth=True)


# --------------------------------------------------------------------------- #
# Primitive builders (return objects with transforms applied unless noted)
# --------------------------------------------------------------------------- #


def _dir_noise(direction, seed):
    """Smooth deterministic pseudo-noise on a direction (for rock/foliage)."""
    d = Vector(direction).normalized()
    return (
        math.sin(d.x * 5.1 + seed) * 0.45
        + math.sin(d.y * 6.3 + seed * 1.7 + d.z * 3.0) * 0.3
        + math.sin(d.z * 7.7 + seed * 0.6 + d.x * 2.0) * 0.25
    )


def ellipsoid(name, center, radii, mat=None, seg=20, rings=14, noise_amp=0.0, seed=1, apply_location=False):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=max(6, int(seg)), ring_count=max(4, int(rings)), radius=1.0, location=tuple(center)
    )
    obj = bpy.context.active_object
    obj.name = name
    if noise_amp:
        for v in obj.data.vertices:
            d = Vector(v.co).normalized()
            v.co = d * (1.0 + noise_amp * _dir_noise(d, seed))
    obj.scale = tuple(radii)
    if apply_location:
        apply_all_transforms(obj)
    else:
        _activate(obj)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    assign_material(obj, mat)
    set_smooth(obj)
    return obj


def box(name, center, size, mat=None, rotation=(0, 0, 0), bevel=0.0, bevel_segments=2):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=tuple(center), rotation=tuple(rotation))
    obj = bpy.context.active_object
    obj.name = name
    obj.dimensions = tuple(size)
    apply_all_transforms(obj)
    assign_material(obj, mat)
    if bevel:
        add_bevel(obj, bevel, bevel_segments)
    set_smooth(obj)
    return obj


def limb(name, p1, p2, r1, r2, mat=None, seg=16, bulge=0.0):
    """Tapered limb segment from p1 to p2 with an optional muscle bulge.

    Built as a multi-ring loft (not a 2-ring cone) so Subdivision Surface
    modifiers keep the ends full instead of collapsing them to points.
    """
    p1, p2 = Vector(p1), Vector(p2)
    direction = p2 - p1
    length = max(direction.length, 1e-4)
    quat = Vector((0, 0, 1)).rotation_difference(direction.normalized())
    n1 = quat @ Vector((1, 0, 0))
    n2 = quat @ Vector((0, 1, 0))
    seg = max(6, int(seg))
    ts = (0.0, 0.15, 0.38, 0.62, 0.85, 1.0)
    rings = []
    for tt in ts:
        radius = float(r1) + (float(r2) - float(r1)) * tt
        if bulge:
            radius *= 1.0 + bulge * (math.sin(math.pi * tt) ** 1.5)
        center = p1 + direction * tt
        ring = []
        for k in range(seg):
            a = 2 * math.pi * k / seg
            ring.append(center + (n1 * math.cos(a) + n2 * math.sin(a)) * radius)
        rings.append(ring)
    obj = loft(name, rings, mat, cap_start=True, cap_end=True, smooth=True)
    return obj

def cone_at(name, base, direction, length, radius, mat=None, seg=14):
    base = Vector(base)
    tip = base + Vector(direction).normalized() * float(length)
    return limb(name, base, tip, radius, 0.0012, mat, seg=seg, bulge=0.0)


def torus(name, center, major, minor, mat=None, rotation=(0, 0, 0), major_seg=24, minor_seg=10):
    bpy.ops.mesh.primitive_torus_add(
        major_radius=float(major),
        minor_radius=float(minor),
        major_segments=max(8, int(major_seg)),
        minor_segments=max(5, int(minor_seg)),
        location=tuple(center),
        rotation=tuple(rotation),
    )
    obj = bpy.context.active_object
    obj.name = name
    apply_all_transforms(obj)
    assign_material(obj, mat)
    set_smooth(obj)
    return obj


def partial_sphere_cap(name, center, radii, mat=None, seg=24, rings=10,
                       phi_start=0.0, phi_end=2 * math.pi, theta_end=math.pi * 0.55,
                       theta_end_front=None, noise_amp=0.0, seed=1):
    """Spherical cap (theta from +Z). Front is -Y; theta_end_front extends lower."""
    center = Vector(center)
    verts, uvs, faces = [], [], []
    for j in range(rings + 1):
        vt = j / rings
        for i in range(seg + 1):
            u = i / seg
            phi = phi_start + (phi_end - phi_start) * u
            # phi=0 -> +X, phi=pi/2 -> +Y (back), phi=3pi/2 -> -Y (front)
            frontness = clamp01(-math.sin(phi))  # 1 at front (-Y)
            te = theta_end
            if theta_end_front is not None:
                te = lerp(theta_end, theta_end_front, frontness)
            theta = vt * te
            d = Vector((math.sin(theta) * math.cos(phi), math.sin(theta) * math.sin(phi), math.cos(theta)))
            r_scale = 1.0 + noise_amp * _dir_noise(d, seed)
            p = center + Vector((d.x * radii[0], d.y * radii[1], d.z * radii[2])) * r_scale
            verts.append(p)
            uvs.append((u, vt))
    cols = seg + 1
    for j in range(rings):
        for i in range(seg):
            a = j * cols + i
            faces.append((a, a + 1, a + cols + 1, a + cols))
    return create_mesh(name, verts, faces, uvs, mat, smooth=True)


# --------------------------------------------------------------------------- #
# Armature + analytic skinning
# --------------------------------------------------------------------------- #


def build_armature(name, bone_defs):
    """bone_defs: [{name,parent,head,tail,pref_z}]. pref_z aligns bone local Z."""
    arm_data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, arm_data)
    bpy.context.collection.objects.link(arm)
    _activate(arm)
    bpy.ops.object.mode_set(mode="EDIT")
    created = {}
    for bd in bone_defs:
        eb = arm_data.edit_bones.new(bd["name"])
        eb.head = tuple(bd["head"])
        eb.tail = tuple(bd["tail"])
        created[bd["name"]] = eb
    for bd in bone_defs:
        eb = created[bd["name"]]
        if bd.get("parent"):
            eb.parent = created[bd["parent"]]
            eb.use_connect = False
        pref = bd.get("pref_z")
        if pref is not None:
            direction = (Vector(bd["tail"]) - Vector(bd["head"])).normalized()
            if abs(direction.dot(Vector(pref).normalized())) < 0.92:
                try:
                    eb.align_roll(Vector(pref))
                except Exception:
                    pass
    bpy.ops.object.mode_set(mode="OBJECT")
    return arm


def segment_distance(point, a, b):
    p, a, b = Vector(point), Vector(a), Vector(b)
    ab = b - a
    denom = ab.length_squared
    if denom < 1e-12:
        return (p - a).length
    t = clamp01((p - a).dot(ab) / denom)
    return (p - (a + ab * t)).length


def bone_provider(bone_name, a, b, radius, power=2.0):
    """Influence provider: gaussian falloff around segment a-b (rest space)."""

    def fn(point):
        d = segment_distance(point, a, b)
        return math.exp(-((d / max(radius, 1e-4)) ** power))

    return (bone_name, fn)


def const_provider(bone_name, value=1.0):
    return (bone_name, lambda point: value)


def assign_weights(obj, providers, max_influences=4):
    """Paint normalized top-4 weights from (bone_name, weight_fn) providers."""
    if obj.type != "MESH":
        return obj
    # Bake transforms so local coords == armature space.
    if obj.parent is None:
        try:
            apply_all_transforms(obj)
        except Exception:
            pass
    mesh = obj.data
    groups = {}
    for bone_name, _ in providers:
        if bone_name not in groups:
            groups[bone_name] = obj.vertex_groups.new(name=bone_name)
    matrix = obj.matrix_world
    for v in mesh.vertices:
        world = matrix @ v.co
        scored = []
        for bone_name, fn in providers:
            w = fn(world)
            if w > 1e-5:
                scored.append((bone_name, w))
        if not scored:
            # Fallback: nearest provider's bone gets full weight.
            bone_name = providers[0][0]
            groups[bone_name].add([v.index], 1.0, "REPLACE")
            continue
        scored.sort(key=lambda item: -item[1])
        scored = scored[:max_influences]
        total = sum(w for _, w in scored)
        for bone_name, w in scored:
            groups[bone_name].add([v.index], w / total, "REPLACE")
    smooth = getattr(obj.data, "use_auto_smooth", None)
    return obj


def skin(obj, arm, subdiv_levels=0):
    if subdiv_levels:
        add_subdiv(obj, subdiv_levels)
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    if obj.parent is None:
        obj.parent = arm
    return obj



def strip_subdiv(obj):
    """Remove Subdivision modifiers only (keep Armature/Bevel intact)."""
    for mod in list(obj.modifiers):
        if mod.type == "SUBSURF":
            obj.modifiers.remove(mod)
    return obj

def parent_object(obj, parent):
    """Parent preserving the object's current world transform."""
    bpy.context.view_layer.update()
    mw = obj.matrix_world.copy()
    obj.parent = parent
    obj.matrix_parent_inverse = parent.matrix_world.inverted()
    obj.matrix_world = mw
    return obj


# --------------------------------------------------------------------------- #
# Animation helpers
# --------------------------------------------------------------------------- #


def _action_fcurves(action):
    """All F-Curves of an action across Blender versions (legacy + slotted)."""
    found = []
    try:
        for layer in action.layers:
            for strip in layer.strips:
                bag = getattr(strip, "channelbag", None)
                if bag is not None:
                    found.extend(list(bag.fcurves))
    except Exception:
        pass
    if found:
        return found
    try:
        legacy = action.fcurves
        return list(legacy) if legacy else []
    except Exception:
        return []


def keyframe_armature_travel(arm, total_frames, distance):
    """Root motion: translate the whole armature along -Y (character front)
    from 0 to -distance over the clip, linear. Frame 1 stays at the origin
    so the exported bind pose is unshifted; engines loop back to the start."""
    arm.location = (0.0, 0.0, 0.0)
    arm.keyframe_insert(data_path="location", frame=1)
    arm.location = (0.0, -float(distance), 0.0)
    arm.keyframe_insert(data_path="location", frame=int(total_frames))
    arm.location = (0.0, 0.0, 0.0)
    act = arm.animation_data.action if arm.animation_data else None
    if act:
        for fc in _action_fcurves(act):
            if fc.data_path == "location":
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"


def prepare_action(arm, clip_name):
    arm.rotation_mode = "XYZ"
    if arm.animation_data is None:
        arm.animation_data_create()
    act = bpy.data.actions.new(clip_name)
    arm.animation_data.action = act
    # Blender 4.4+ slotted actions: adopt the first slot if one exists.
    try:
        slots = getattr(act, "slots", None)
        if slots and len(slots):
            arm.animation_data.action_slot = slots[0]
    except Exception:
        pass
    for pb in arm.pose.bones:
        pb.rotation_mode = "XYZ"
    return act


def key_pose(arm, bone_name, frame, rot=None, loc=None):
    pb = arm.pose.bones.get(bone_name)
    if pb is None:
        return
    if rot is not None:
        pb.rotation_euler = rot
        pb.keyframe_insert(data_path="rotation_euler", index=-1, frame=frame)
    if loc is not None:
        pb.location = loc
        pb.keyframe_insert(data_path="location", index=-1, frame=frame)


def reset_pose(arm):
    for pb in arm.pose.bones:
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)


# --------------------------------------------------------------------------- #
# Scene finish + export
# --------------------------------------------------------------------------- #


def evaluated_triangles(obj, depsgraph):
    try:
        eo = obj.evaluated_get(depsgraph)
        mesh = eo.to_mesh()
        mesh.calc_loop_triangles()
        count = len(mesh.loop_triangles)
        eo.to_mesh_clear()
        return count
    except Exception:
        return 0


def _merge_glb_animations(glb_path, clip_name):
    """Fold every exported animation into the single named clip (post-export).

    With ``export_animation_mode="ACTIONS"`` the exporter emits one glTF
    animation per Blender action. Generators that keyframe helper objects
    (e.g. the car's wheel hubs) therefore produce extra ``Wheel.NAction``
    clips, and single-clip playback (our web viewer, most engines) would
    miss the wheel spin entirely. Merge all channels/samplers into the
    clip named ``clip_name`` (sampler indices remapped, duplicate
    node+path channels dropped in favour of the clip's own, binary chunk
    untouched). No-op for single-animation files. Beta finding F4/§10.43.
    """
    import json as _json
    import struct as _struct

    try:
        with open(glb_path, "rb") as fh:
            data = fh.read()
    except OSError:
        return
    if data[:4] != b"glTF":
        return
    json_len = _struct.unpack("<I", data[12:16])[0]
    gltf = _json.loads(data[20:20 + json_len])
    anims = gltf.get("animations") or []
    if len(anims) < 2:
        return
    keep_idx = next((i for i, a in enumerate(anims) if a.get("name") == clip_name), 0)
    keep = anims[keep_idx]
    merged_channels = list(keep.get("channels", []))
    merged_samplers = list(keep.get("samplers", []))
    seen = {
        (ch.get("target", {}).get("node"), ch.get("target", {}).get("path"))
        for ch in merged_channels
    }
    for i, anim in enumerate(anims):
        if i == keep_idx:
            continue
        offset = len(merged_samplers)
        merged_samplers.extend(anim.get("samplers", []))
        for chan in anim.get("channels", []):
            target = chan.get("target", {})
            key = (target.get("node"), target.get("path"))
            if key in seen:
                continue
            seen.add(key)
            merged_channels.append(
                {"sampler": chan["sampler"] + offset, "target": target}
            )
    keep["channels"] = merged_channels
    keep["samplers"] = merged_samplers
    gltf["animations"] = [keep]
    json_bytes = _json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    rest = data[20 + json_len:]
    total = 12 + 8 + len(json_bytes) + len(rest)
    out = bytearray()
    out += b"glTF" + _struct.pack("<II", 2, total)
    out += _struct.pack("<I", len(json_bytes)) + b"JSON" + json_bytes
    out += rest
    with open(glb_path, "wb") as fh:
        fh.write(bytes(out))
    print(
        f"EXPORT: merged {len(anims) - 1} extra animation(s) into {clip_name!r} "
        f"({len(merged_channels)} channels)"
    )


def finish_and_export(recipe, preset_cfg, out_glb, out_blend):
    """Frame the scene from the active action, save .blend, export GLB."""
    scene = bpy.context.scene
    fps = int(recipe.get("animation", {}).get("fps", 30))
    scene.render.fps = fps
    clip_name = recipe.get("animation", {}).get("clip", "idle")
    frame_end = 1
    for arm in bpy.data.objects:
        if arm.type == "ARMATURE" and arm.animation_data and arm.animation_data.action:
            act = arm.animation_data.action
            frame_end = max(frame_end, int(act.frame_range[1]) if hasattr(act, "frame_range") else 1)
    # Object-level animated roots (cars, props) may extend the range too.
    for act in bpy.data.actions:
        try:
            frame_end = max(frame_end, int(act.frame_range[1]))
        except Exception:
            pass
    scene.frame_start = 1
    scene.frame_end = max(frame_end, 1)
    action_name = None
    for arm in bpy.data.objects:
        if arm.type == "ARMATURE" and arm.animation_data and arm.animation_data.action:
            action_name = arm.animation_data.action.name
            break
    if action_name is None and bpy.data.actions:
        action_name = bpy.data.actions[0].name

    # Pack generated images so the .blend is self-contained.
    for img in bpy.data.images:
        try:
            if img.size[0] > 0 and not img.packed_file:
                img.pack()
        except Exception:
            pass

    depsgraph = bpy.context.evaluated_depsgraph_get()
    total_tris = 0
    mesh_info = []
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            tris = evaluated_triangles(obj, depsgraph)
            total_tris += tris
            mesh_info.append({"name": obj.name, "triangles": tris})
    bone_names = []
    for obj in bpy.data.objects:
        if obj.type == "ARMATURE":
            bone_names = [b.name for b in obj.data.bones]
            break

    for path in (out_glb, out_blend):
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out_blend))

    exporter_kwargs = dict(
        filepath=os.path.abspath(out_glb),
        export_format="GLB",
        use_selection=False,
        export_animations=True,
        export_apply=True,
        export_yup=True,
    )
    # Optional Draco mesh compression (recipe-level flag): typically
    # -25..-40% file size; needs a Draco-capable viewer at runtime.
    draco = bool(recipe.get("draco"))
    draco_kwargs = {}
    if draco:
        draco_kwargs = dict(
            export_draco_mesh_compression_enable=True,
            export_draco_mesh_compression_level=7,
        )
    # Prefer per-action clips when the exporter supports the option (4.x).
    try:
        bpy.ops.export_scene.gltf(
            **exporter_kwargs,
            export_animation_mode="ACTIONS",
            export_frame_range=True,
            export_force_sampling=True,
            **draco_kwargs,
        )
    except TypeError:
        if draco_kwargs:
            print("DRACO_UNAVAILABLE: retrying export without Draco")
        bpy.ops.export_scene.gltf(**exporter_kwargs)
        draco = False

    # Single-clip guarantee: fold helper-object actions (car wheels, ...)
    # into the named clip so every viewer plays the complete animation.
    _merge_glb_animations(out_glb, clip_name)
    if any(a.name == clip_name for a in bpy.data.actions):
        action_name = clip_name

    return {
        "triangles": int(total_tris),
        "target_triangles": preset_cfg.get("target_tris"),
        "meshes": mesh_info,
        "mesh_count": len(mesh_info),
        "bones": bone_names,
        "animations": [action_name] if action_name else [],
        "clip": clip_name,
        "frames": int(scene.frame_end),
        "fps": fps,
        "duration_seconds": round(max(scene.frame_end - 1, 0) / float(fps), 3),
        "draco": draco,
        "blender_version": bpy.app.version_string,
    }
