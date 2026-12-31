"""Procedural humanoid character generator + skeleton animation.

The character is built from lofted/limbed primitives with analytically
painted weights (smooth blends at joints), Subdivision Surface detail from
the quality preset, and generated PBR textures (skin/fabric/metal) that pack
into the GLB.  Animation clips are keyframed procedurally from sine cycles —
no external mocap assets are needed or redistributed.

Coordinate conventions: Z up, front is -Y.  Bone local axes are aligned with
``pref_z = front`` so:
  * spine/head/chest bones (pointing up): local X = world X, local Y = up,
    local Z = front.  Lean forward = rotation about local X, positive.
  * limb bones (pointing down): local X = -world X, local Y = down,
    local Z = front.  Swing forward = local X positive; knee bend (foot
    backward) = local X negative; elbow bend = local X positive; raising an
    arm sideways uses local Z (right arm positive = outward).
"""

from __future__ import annotations

import math

import bpy
from mathutils import Vector

import common
from common import (
    apply_all_transforms,
    clamp01,
    assign_material,
    assign_weights,
    bone_provider,
    box,
    build_armature,
    cone_at,
    create_mesh,
    ellipsoid,
    ellipse_ring,
    key_pose,
    keyframe_armature_travel,
    limb,
    loft,
    make_material,
    parent_object,
    partial_sphere_cap,
    prepare_action,
    reset_pose,
    set_seed,
    strip_subdiv,
    skin,
    smoothstep,
    torus,
    tube_along_points,
)

FRONT = Vector((0.0, -1.0, 0.0))


def _v(x, y, z):
    return Vector((float(x), float(y), float(z)))


def _lerp_keys(t, keys):
    """keys: sorted [(t, value)] -> smooth interpolation."""
    if t <= keys[0][0]:
        return keys[0][1]
    if t >= keys[-1][0]:
        return keys[-1][1]
    for i in range(len(keys) - 1):
        t0, v0 = keys[i]
        t1, v1 = keys[i + 1]
        if t0 <= t <= t1:
            local = (t - t0) / max(t1 - t0, 1e-6)
            return v0 + (v1 - v0) * smoothstep(local)
    return keys[-1][1]


def _skeleton(p):
    """Return (bone_defs, joints dict) for proportions in params ``p``."""
    H = p["height"]
    hip_z = H * p["leg_ratio"]
    ankle_z = H * 0.045
    head_rz = H * 0.072 * p["head_size"]
    head_cz = H - head_rz * 0.98
    shoulder_z = H * 0.80
    neck_base_z = H * 0.815
    shoulder_x = H * 0.115 * p["shoulder_width"]
    hip_x = H * 0.048 * p["hip_width"]

    joints = {
        "H": H,
        "hip_z": hip_z,
        "ankle_z": ankle_z,
        "head_cz": head_cz,
        "head_rz": head_rz,
        "head_rx": H * 0.066 * p["head_size"],
        "head_ry": H * 0.072 * p["head_size"],
        "shoulder_z": shoulder_z,
        "neck_base_z": neck_base_z,
        "shoulder_x": shoulder_x,
        "hip_x": hip_x,
    }

    def B(name, parent, head, tail):
        return {"name": name, "parent": parent, "head": head, "tail": tail, "pref_z": FRONT}

    bones = [
        B("hips", None, _v(0, 0, hip_z - 0.015 * H), _v(0, 0, hip_z + 0.09 * H)),
        B("spine", "hips", _v(0, 0, hip_z + 0.09 * H), _v(0, 0, H * 0.66)),
        B("chest", "spine", _v(0, 0, H * 0.66), _v(0, 0, neck_base_z)),
        B("neck", "chest", _v(0, 0, neck_base_z), _v(0, 0, head_cz - head_rz * 0.35)),
        B("head", "neck", _v(0, 0, head_cz - head_rz * 0.55), _v(0, 0, head_cz + head_rz * 0.8)),
    ]

    upper_len = H * 0.165
    fore_len = H * 0.145
    hand_len = H * 0.095
    leg_len = hip_z - ankle_z
    for side, s in (("R", 1), ("L", -1)):
        prefix_shoulder = f"shoulder.{side}"
        shoulder_joint = _v(s * shoulder_x, 0, shoulder_z)
        upper_dir = _v(s * 0.21, -0.05, -1.0).normalized()
        elbow = shoulder_joint + upper_dir * upper_len
        fore_dir = _v(s * 0.10, -0.14, -1.0).normalized()
        wrist = elbow + fore_dir * fore_len
        hand_dir = _v(s * 0.03, -0.10, -1.0).normalized()
        fingertips = wrist + hand_dir * hand_len

        hip_joint = _v(s * hip_x, 0, hip_z)
        knee = _v(s * hip_x * 0.92, -H * 0.004, hip_z - leg_len * 0.52)
        ankle = _v(s * hip_x * 0.85, 0.001 * H, ankle_z)
        toe = ankle + _v(0, -H * 0.105, -H * 0.028)

        bones += [
            B(prefix_shoulder, "chest", _v(s * 0.03 * H, 0, shoulder_z), shoulder_joint),
            B(f"upper_arm.{side}", prefix_shoulder, shoulder_joint, elbow),
            B(f"forearm.{side}", f"upper_arm.{side}", elbow, wrist),
            B(f"hand.{side}", f"forearm.{side}", wrist, fingertips),
            B(f"thigh.{side}", "hips", hip_joint, knee),
            B(f"shin.{side}", f"thigh.{side}", knee, ankle),
            B(f"foot.{side}", f"shin.{side}", ankle, toe),
        ]
        joints[f"shoulder.{side}"] = shoulder_joint
        joints[f"elbow.{side}"] = elbow
        joints[f"wrist.{side}"] = wrist
        joints[f"fingertips.{side}"] = fingertips
        joints[f"hip.{side}"] = hip_joint
        joints[f"knee.{side}"] = knee
        joints[f"ankle.{side}"] = ankle
        joints[f"toe.{side}"] = toe
        joints[f"upper_dir.{side}"] = upper_dir
        joints[f"fore_dir.{side}"] = fore_dir
        joints[f"hand_dir.{side}"] = hand_dir
    return bones, joints


def _providers(bones_by_name, joints, p, radius_scale=1.0):
    """Build (bone, a, b, radius) table used to derive weight providers."""
    H = p["height"]
    table = {}
    for name in ("hips", "spine", "chest", "neck", "head"):
        bd = bones_by_name[name]
        table[name] = (bd["head"], bd["tail"], H * 0.10 * radius_scale)
    table["neck"] = (bones_by_name["neck"]["head"], bones_by_name["neck"]["tail"], H * 0.055 * radius_scale)
    table["head"] = (
        bones_by_name["head"]["head"],
        bones_by_name["head"]["tail"],
        joints["head_rz"] * 1.25 * radius_scale,
    )
    for side in ("R", "L"):
        for bone, r in (
            (f"shoulder.{side}", 0.07),
            (f"upper_arm.{side}", 0.055),
            (f"forearm.{side}", 0.045),
            (f"hand.{side}", 0.042),
            (f"thigh.{side}", 0.075),
            (f"shin.{side}", 0.055),
            (f"foot.{side}", 0.05),
        ):
            bd = bones_by_name[bone]
            table[bone] = (bd["head"], bd["tail"], H * r * radius_scale)
    return table


def _prov(table, names):
    out = []
    for n in names:
        a, b, r = table[n]
        out.append(bone_provider(n, a, b, r))
    return out


def build_character_meshes(p, cfg, seed):
    """Build all meshes; returns (armature, skinned_objects)."""
    rng = set_seed(seed)
    H = p["height"]
    muscle = p["muscle"]
    weight = p["body_weight"]
    tex_size = cfg["texture"]
    radial = cfg["radial"]
    subdiv = cfg["subdiv"]
    detail = cfg["detail"]
    bevel_seg = cfg["bevel"]
    hi_tex = cfg["preset"] if "preset" in cfg else None
    make_normal = tex_size >= 1024

    bone_defs, J = _skeleton(p)
    bones_by_name = {b["name"]: b for b in bone_defs}
    arm = build_armature("CharacterRig", bone_defs)
    table = _providers(bones_by_name, J, p)
    table_big = _providers(bones_by_name, J, p, radius_scale=1.3)

    thigh_r = H * (0.044 + muscle * 0.014 + weight * 0.010)
    upper_r = H * (0.030 + muscle * 0.013 + weight * 0.006)
    fore_r = upper_r * 0.78

    skin_mat = make_material(
        "Skin", p["skin_tone"], roughness=0.55, texture_kind="skin",
        texture_size=tex_size, seed=seed + 11, make_roughness=True, make_normal=make_normal,
    )
    hair_mat = make_material(
        "Hair", p["hair_color"], roughness=0.52, texture_kind="fabric",
        texture_size=max(tex_size // 2, 256), seed=seed + 23, make_normal=make_normal,
    )
    eye_white_mat = make_material("EyeWhite", "#f4f1ea", roughness=0.22)
    iris_mat = make_material("Iris", p["eye_color"], roughness=0.18)
    pupil_mat = make_material("Pupil", "#101010", roughness=0.25)
    mouth_mat = make_material("Mouth", "#9c5546", roughness=0.55)
    top_mat = make_material(
        "OutfitTop", p["top_color"], roughness=0.72, texture_kind="fabric",
        texture_size=tex_size, seed=seed + 37, make_roughness=dbest(tex_size), make_normal=make_normal,
    )
    bottom_mat = make_material(
        "OutfitBottom", p["bottom_color"], roughness=0.76, texture_kind="fabric",
        texture_size=tex_size, seed=seed + 41, make_normal=make_normal,
    )
    shoe_mat = make_material(
        "Shoes", p["shoe_color"], roughness=0.42, texture_kind="leather",
        texture_size=max(tex_size // 2, 256), seed=seed + 43,
    )

    def skinned(obj, provider_names, big=False, sub=None):
        assign_weights(obj, _prov(table_big if big else table, provider_names))
        skin(obj, arm, subdiv if sub is None else sub)
        return obj

    Hv = H
    hip_z = J["hip_z"]
    head_cz = J["head_cz"]
    hr_x, hr_y, hr_z = J["head_rx"], J["head_ry"], J["head_rz"]

    # ------------------------------- Torso ------------------------------- #
    hip_outer_x = J["hip_x"] + thigh_r * 0.8
    waist_x = H * 0.082 * (1 + weight * 0.35) * (1 - muscle * 0.06)
    chest_x = H * 0.096 * p["shoulder_width"] * (0.92 + muscle * 0.22) * (1 + weight * 0.10)

    def torso_radii(t):
        rx = _lerp_keys(t, [(0.0, hip_outer_x), (0.28, waist_x), (0.62, chest_x),
                            (0.85, chest_x * 0.94), (1.0, H * 0.055 * p["shoulder_width"])])
        ry = rx * _lerp_keys(t, [(0.0, 0.72), (0.4, 0.66), (0.75, 0.64), (1.0, 0.7)])
        belly = -weight * 0.020 * H * math.sin(math.pi * clamp01((t - 0.05) / 0.75))
        return rx, ry, belly

    def torso_loft(name_prefix, z_bottom, z_top, scale, mat, provider_names, rings_n=10, cap_top=True):
        rings = []
        for i in range(rings_n):
            tt = i / (rings_n - 1)
            gx = _lerp_keys(tt, [(0.0, 0.0), (1.0, 1.0)])  # placeholder for clarity
            z_global = z_bottom + (z_top - z_bottom) * tt
            t_global = (z_global - (hip_z - 0.05 * H)) / max(H * 0.80 + 0.03 * H - (hip_z - 0.05 * H), 1e-6)
            rx, ry, cy = torso_radii(clamp01(t_global))
            # Scale radii around the *global* torso profile but keep clothing
            # anchored to its own z-range.
            unscaled_bottom_rx, _, _ = torso_radii(0.0)
            rx = rx * scale
            ry = ry * scale
            rings.append(ellipse_ring(_v(0, cy * scale, z_global), rx, ry, radial))
        obj = loft(name_prefix, rings, mat, cap_start=True, cap_end=cap_top)
        return skinned(obj, provider_names, big=True)

    torso_providers = ["hips", "spine", "chest", "neck"]
    torso = torso_loft("Torso", hip_z - 0.055 * H, J["shoulder_z"] + 0.035 * H, 1.0, skin_mat, torso_providers)
    pelvis = ellipsoid("Pelvis", _v(0, 0, hip_z - 0.005 * H),
                       (hip_outer_x, hip_outer_x * 0.72, H * 0.068), skin_mat,
                       seg=max(radial, 16), rings=max(int(radial * 0.7), 10))
    skinned(pelvis, ["hips", "spine"], big=True)

    # Neck
    neck_obj = limb("Neck", _v(0, 0, J["neck_base_z"] - 0.01 * H),
                    _v(0, 0, head_cz - hr_z * 0.30), H * 0.033 * p["head_size"],
                    H * 0.030 * p["head_size"], skin_mat, seg=radial)
    skinned(neck_obj, ["neck", "head", "chest"])

    # ------------------------------- Head -------------------------------- #
    head_obj = ellipsoid("Head", _v(0, 0, head_cz), (hr_x, hr_y, hr_z), skin_mat,
                         seg=max(radial + 4, 18), rings=max(int(radial * 0.8), 12))
    # Shape the jaw/chin/forehead on the baked sphere verts (local = radii space,
    # object origin at world centre before weight painting applies transforms).
    apply_all_transforms(head_obj)
    for v in head_obj.data.vertices:
        lx, ly, lz = v.co.x, v.co.y - 0.0, v.co.z
        # After apply, verts are in world coords (origin baked at 0,0,0 + centre offset in verts)
        wx, wy, wz = v.co.x, v.co.y, v.co.z
        ux = (wx) / max(hr_x, 1e-6)
        uy = (wy) / max(hr_y, 1e-6)
        uz = (wz - head_cz) / max(hr_z, 1e-6)
        taper = 1.0
        if uz < 0:
            taper -= 0.16 * smoothstep((-uz - 0.05) / 0.9)
            taper += (p["jaw_width"] - 1.0) * 0.16 * smoothstep(-uz / 0.8)
        if abs(ux) > 0.55 and -0.35 < uz < 0.25:
            taper += 0.03  # cheekbones
        v.co.x = wx * taper
        if uy < -0.72 and uz > 0.25:
            v.co.y = wy * 0.965  # flatter forehead
    skinned(head_obj, ["head", "neck"])

    def head_part(obj, providers=("head",)):
        return skinned(obj, list(providers))

    # Nose
    nose_r = p["nose_size"]
    nose = ellipsoid("Nose", _v(0, -hr_y * 0.90, head_cz - hr_z * 0.14),
                     (0.015 * H * nose_r, 0.022 * H * nose_r, 0.027 * H * nose_r), skin_mat,
                     seg=max(radial // 2, 10), rings=8)
    head_part(nose)
    # Ears
    for side, s in (("R", 1), ("L", -1)):
        ear = ellipsoid(f"Ear.{side}", _v(s * hr_x * 0.99, 0, head_cz - hr_z * 0.05),
                        (0.011 * H, 0.019 * H, 0.028 * H), skin_mat, seg=12, rings=8)
        head_part(ear)
    # Eyes
    for side, s in (("R", 1), ("L", -1)):
        ex = s * hr_x * 0.42
        ey = -hr_y * 0.79
        ez = head_cz + hr_z * 0.10
        eye = ellipsoid(f"Eye.{side}", _v(ex, ey, ez),
                        (0.0085 * H * p["head_size"], 0.007 * H, 0.0068 * H * p["head_size"]),
                        eye_white_mat, seg=max(radial // 2, 12), rings=10)
        head_part(eye)
        iris = ellipsoid(f"Iris.{side}", _v(ex, ey - hr_y * 0.09, ez),
                         (0.0046 * H * p["head_size"], 0.005 * H, 0.0046 * H * p["head_size"]),
                         iris_mat, seg=14, rings=10)
        head_part(iris)
        if detail >= 0.5:
            pupil = ellipsoid(f"Pupil.{side}", _v(ex, ey - hr_y * 0.20, ez),
                              (0.0023 * H, 0.0028 * H, 0.0023 * H), pupil_mat, seg=10, rings=8)
            head_part(pupil, ("head",))
            try:
                strip_subdiv(pupil)
            except Exception:
                pass
            hi_mat = make_material(f"EyeSparkle.{side}", "#ffffff", roughness=0.1,
                                   emission="#ffffff", emission_strength=0.6) if side == "R" else iris_mat
            if side == "R":
                spark = ellipsoid("EyeSparkle", _v(ex + 0.003 * H, ey - hr_y * 0.21, ez + 0.0035 * H),
                                  (0.0012 * H, 0.0014 * H, 0.0012 * H), hi_mat, seg=8, rings=6)
                head_part(spark, ("head",))
                strip_subdiv(spark)
        # Brow
        brow = box(f"Brow.{side}", _v(ex, -hr_y * 0.92, head_cz + hr_z * 0.33),
                   (0.030 * H * p["head_size"], 0.007 * H, 0.0055 * H), hair_mat,
                   rotation=(0.25, 0, s * -0.10), bevel=0.002 * H, bevel_segments=2)
        head_part(brow, ("head",))
        strip_subdiv(brow)
    # Mouth (flattened torus = stylised lips)
    mouth = torus("Mouth", _v(0, -hr_y * 0.93, head_cz - hr_z * 0.55),
                  0.016 * H * p["head_size"], 0.0036 * H, mouth_mat,
                  rotation=(math.pi / 2 - 0.35, 0, 0), major_seg=max(radial, 16), minor_seg=8)
    mouth.scale = (1.15, 1.0, 0.55)
    apply_all_transforms(mouth)
    head_part(mouth, ("head",))
    strip_subdiv(mouth)

    # Glasses: frame rings + bridge + temples around the eyes (front is -Y).
    glasses_style = p.get("glasses", "none")
    if glasses_style != "none":
        frame_mat = make_material("GlassesFrame", "#26262b", roughness=0.35, metallic=0.5)
        shade_mat = make_material("Shades", "#101216", roughness=0.08, metallic=0.25, alpha=0.96)
        lens_r = 0.0165 * H * p["head_size"]
        eye_y = -hr_y * 0.95
        eye_z = head_cz + hr_z * 0.10
        tube_r = 0.0024 * H
        for s in (1, -1):
            ex = s * hr_x * 0.42
            if glasses_style == "shades":
                lens = ellipsoid(f"Shade.{s}", _v(ex, eye_y, eye_z),
                                 (lens_r * 1.3, H * 0.004, lens_r * 0.66),
                                 shade_mat, seg=max(radial // 2, 14), rings=10)
                head_part(lens, ("head",))
                strip_subdiv(lens)
            else:
                ring = torus(f"Glasses.{s}", _v(ex, eye_y, eye_z), lens_r, tube_r,
                             frame_mat, rotation=(math.pi / 2, 0, 0),
                             major_seg=max(radial, 20), minor_seg=8)
                if glasses_style == "square":
                    ring.scale = (1.28, 0.84, 1.0)
                    apply_all_transforms(ring)
                head_part(ring, ("head",))
                strip_subdiv(ring)
            temple = limb(f"Temple.{s}", _v(ex + s * lens_r * 0.95, -hr_y * 0.92, eye_z + lens_r * 0.3),
                          _v(s * hr_x * 0.97, -hr_y * 0.08, head_cz + hr_z * 0.02),
                          tube_r, tube_r, frame_mat, seg=8)
            head_part(temple, ("head",))
        bridge = limb("GlassesBridge", _v(-lens_r * 0.55, eye_y, eye_z + lens_r * 0.3),
                      _v(lens_r * 0.55, eye_y, eye_z + lens_r * 0.3),
                      tube_r, tube_r, frame_mat, seg=8)
        head_part(bridge, ("head",))

    # ------------------------------- Hair -------------------------------- #
    hair_style = p["hair_style"]
    hair_len = p["hair_length"]

    def hair_cap(name, front_te, side_te, noise=0.02, scale=1.07):
        cap = partial_sphere_cap(
            name, _v(0, hr_y * 0.06, head_cz + hr_z * 0.10),
            (hr_x * scale, hr_y * scale, hr_z * scale), hair_mat,
            seg=max(radial, 18), rings=max(radial // 2, 8),
            theta_end=side_te, theta_end_front=front_te, noise_amp=noise, seed=seed + 5,
        )
        return skinned(cap, ["head", "neck"], big=True)

    if hair_style == "short":
        hair_cap("Hair", front_te=1.16, side_te=1.72, noise=0.02 + detail * 0.02)
    elif hair_style == "curly":
        hair_cap("Hair", front_te=1.30, side_te=1.85, noise=0.10 + detail * 0.08, scale=1.18)
    elif hair_style == "long":
        hair_cap("Hair", front_te=1.30, side_te=1.55, noise=0.025)
        end_z = max(hip_z + 0.02 * H, head_cz - (0.16 * H + hair_len * 0.38 * H))
        steps = 5
        for i in range(steps):
            tt = i / max(steps - 1, 1)
            cz = (head_cz + hr_z * 0.55) + (end_z - (head_cz + hr_z * 0.55)) * tt
            back_y = hr_y * 0.72 + tt * 0.028 * H
            rad_x = (hr_x * 0.96) * (1.07 - 0.35 * tt * (1 - hair_len * 0.4))
            blob = ellipsoid(f"HairBack.{i}", _v(0, back_y, cz),
                             (rad_x, H * 0.034, H * 0.085), hair_mat,
                             seg=max(radial // 2, 12), rings=10)
            skinned(blob, ["head", "chest", "spine"], big=True)
        for side, s in (("R", 1), ("L", -1)):
            strand = limb(f"HairStrand.{side}",
                          _v(s * hr_x * 0.82, -hr_y * 0.35, head_cz + hr_z * 0.30),
                          _v(s * H * 0.085, -H * 0.045, end_z + 0.06 * H),
                          H * 0.017, H * 0.009, hair_mat, seg=max(radial // 2, 10))
            skinned(strand, ["head", "chest"], big=True)
    elif hair_style == "ponytail":
        hair_cap("Hair", front_te=1.35, side_te=1.60, noise=0.02)
        tail_len = 0.16 * H + hair_len * 0.34 * H
        pts = []
        radii = []
        base = _v(0, hr_y * 0.78, head_cz + hr_z * 0.62)
        for i in range(5):
            tt = i / 4
            pts.append(base + _v(0.0, 0.020 * H * math.sin(tt * math.pi * 0.7),
                                 -tail_len * tt + 0.02 * H * math.sin(tt * math.pi)))
            radii.append(H * (0.027 * (1 - tt * 0.65)))
        tail = tube_along_points("Ponytail", pts, radii, hair_mat, seg=max(radial // 2, 10))
        skinned(tail, ["head", "chest"], big=True)
        band = torus("HairBand", base + _v(0, 0.004 * H, 0.006 * H), H * 0.027, H * 0.007,
                     top_mat, rotation=(1.1, 0, 0), major_seg=16, minor_seg=8)
        skinned(band, ["head"], big=True)
    elif hair_style == "bun":
        hair_cap("Hair", front_te=1.28, side_te=1.62, noise=0.02)
        bun = ellipsoid("HairBun", _v(0, hr_y * 0.62, head_cz + hr_z * 0.92),
                        (H * 0.038, H * 0.038, H * 0.034), hair_mat,
                        seg=max(radial // 2, 14), rings=10)
        skinned(bun, ["head"], big=True)
    elif hair_style == "mohawk":
        moh = ellipsoid("HairMohawk", _v(0, 0, head_cz + hr_z * 0.98),
                        (H * 0.013, hr_y * 0.98, H * (0.040 + hair_len * 0.040)), hair_mat,
                        seg=max(radial // 2, 12), rings=10, noise_amp=0.06, seed=seed + 8)
        skinned(moh, ["head"], big=True)

    # Beard: tapered loft hanging from the jaw (front is -Y).
    beard_style = p.get("beard", "none")
    if beard_style in ("short", "full"):
        drop = hr_z * (1.05 if beard_style == "short" else 1.35)
        beard_rings = []
        for i in range(6):
            tt = i / 5
            z = head_cz - hr_z * 0.28 - drop * tt
            rx = hr_x * (0.90 - (0.52 if beard_style == "short" else 0.42) * tt)
            ry = hr_y * (0.68 - 0.38 * tt)
            cy = -hr_y * 0.22 + tt * hr_y * 0.30  # curve back to hug the neck
            beard_rings.append(ellipse_ring(_v(0, cy, z), rx, ry, radial))
        beard_obj = loft("Beard", beard_rings, hair_mat, cap_start=True, cap_end=True)
        skinned(beard_obj, ["head", "neck"], big=True)

    # ------------------------------ Arms/legs ---------------------------- #
    for side, s in (("R", 1), ("L", -1)):
        shoulder = J[f"shoulder.{side}"]
        elbow = J[f"elbow.{side}"]
        wrist = J[f"wrist.{side}"]
        fingertips = J[f"fingertips.{side}"]
        hip_j = J[f"hip.{side}"]
        knee = J[f"knee.{side}"]
        ankle = J[f"ankle.{side}"]

        ua = limb(f"UpperArm.{side}", shoulder, elbow, upper_r * 1.08, upper_r * 0.74,
                  skin_mat, seg=radial, bulge=muscle * 0.30)
        skinned(ua, [f"upper_arm.{side}"])
        elb = ellipsoid(f"Elbow.{side}", elbow, (upper_r * 0.74,) * 3, skin_mat, seg=14, rings=10)
        skinned(elb, [f"upper_arm.{side}", f"forearm.{side}"])
        fa_r = fore_r
        fa = limb(f"Forearm.{side}", elbow, wrist, fa_r * 0.95, fa_r * 0.58,
                  skin_mat, seg=radial, bulge=muscle * 0.18)
        skinned(fa, [f"forearm.{side}"])
        # Shoulder/deltoid cap
        delt = ellipsoid(f"Deltoid.{side}", shoulder.lerp(elbow, 0.22),
                         (upper_r * 0.98, upper_r * 0.92, upper_r * 0.95), skin_mat, seg=16, rings=12)
        skinned(delt, [f"upper_arm.{side}"])
        # Hand (flattened ellipsoid aligned roughly with hand direction)
        hand_center = wrist.lerp(fingertips, 0.42)
        hand = ellipsoid(f"Hand.{side}", hand_center,
                         (H * 0.027, H * 0.0125, H * 0.040), skin_mat,
                         seg=max(radial // 2, 12), rings=10)
        skinned(hand, [f"hand.{side}"], big=True)
        # Thumb
        thumb_base = wrist.lerp(fingertips, 0.22) + _v(s * H * 0.016, -H * 0.008, 0)
        thumb_tip = thumb_base + _v(s * H * 0.006, -H * 0.014, -H * 0.028)
        thumb = limb(f"Thumb.{side}", thumb_base, thumb_tip, H * 0.0065, H * 0.005,
                     skin_mat, seg=max(radial // 2, 8))
        skinned(thumb, [f"hand.{side}"], big=True)
        if detail >= 0.45:
            knuckle = wrist.lerp(fingertips, 0.82)
            for fi in range(4):
                off = (fi - 1.5) * H * 0.0115
                fbase = knuckle + _v(off, 0, 0)
                ftip = fbase + _v(off * 0.35, -H * 0.004, -H * (0.034 - abs(fi - 1.5) * 0.003))
                finger = limb(f"Finger.{side}.{fi}", fbase, ftip, H * 0.0052, H * 0.0040,
                              skin_mat, seg=8)
                skinned(finger, [f"hand.{side}"], big=True)
                strip_subdiv(finger)

        th = limb(f"Thigh.{side}", hip_j, knee, thigh_r, thigh_r * 0.60,
                  skin_mat, seg=radial, bulge=0.16 + weight * 0.10)
        skinned(th, [f"thigh.{side}"])
        kn = ellipsoid(f"Knee.{side}", knee, (thigh_r * 0.60,) * 3, skin_mat, seg=14, rings=10)
        skinned(kn, [f"thigh.{side}", f"shin.{side}"])
        sh_r = thigh_r * 0.58
        shin = limb(f"Shin.{side}", knee, ankle, sh_r * 0.92, H * 0.027,
                    skin_mat, seg=radial, bulge=0.20)
        skinned(shin, [f"shin.{side}"])
        foot = box(f"Foot.{side}", ankle + _v(0, -H * 0.042, -H * 0.022),
                   (H * 0.052, H * 0.125, H * 0.034), skin_mat,
                   bevel=H * 0.010, bevel_segments=min(bevel_seg, 2))
        strip_subdiv(foot)
        skinned(foot, [f"foot.{side}"], big=True)

    # ------------------------------- Outfit ------------------------------ #
    outfit = p["outfit"]
    belt_mat = make_material("Belt", "#6b4423", roughness=0.6, texture_kind="leather",
                             texture_size=max(tex_size // 2, 256), seed=seed + 53)
    gold_mat = make_material("Gold", "#c9a227", roughness=0.3, metallic=0.95,
                             texture_kind="metal", texture_size=max(tex_size // 2, 256), seed=seed + 59)
    metal_mat = None
    if outfit == "armor":
        metal_mat = make_material("Armor", p["top_color"], roughness=0.32, metallic=0.92,
                                  texture_kind="metal", texture_size=tex_size, seed=seed + 61,
                                  make_normal=make_normal)

    def shell_limb(name, side, joint_a, joint_b, r_a, r_b, mat, providers, seg=None):
        obj = limb(name, joint_a, joint_b, r_a, r_b, mat, seg=seg or radial)
        return skinned(obj, providers, big=True)

    waist_z = hip_z + 0.03 * H
    if outfit == "dress":
        torso_loft("DressTop", waist_z, J["shoulder_z"] + 0.030 * H, 1.09, top_mat, torso_providers)
        skirt_len = H * 0.30
        rings = []
        for i in range(6):
            tt = i / 5
            z = hip_z + 0.05 * H - skirt_len * tt
            rx = H * (0.095 + 0.16 * (tt ** 1.6)) * (0.85 + detail * 0.3)
            rings.append(ellipse_ring(_v(0, 0, z), rx, rx * 0.78, radial))
        skirt = loft("Skirt", rings, top_mat, cap_start=False, cap_end=False)
        skinned(skirt, ["hips", "spine", f"thigh.R", f"thigh.L"], big=True)
        sleeve_end = J["elbow.R"].lerp(J["shoulder.R"], 0.35)
    elif outfit == "armor":
        torso_loft("ArmorTorso", waist_z - 0.01 * H, J["shoulder_z"] + 0.038 * H, 1.16, metal_mat, torso_providers)
        # Helmet cap + nasal guard + cheek guards
        helm = partial_sphere_cap(
            "Helmet", _v(0, hr_y * 0.05, head_cz + hr_z * 0.06),
            (hr_x * 1.14, hr_y * 1.14, hr_z * 1.14), metal_mat,
            seg=max(radial, 18), rings=max(radial // 2, 8),
            theta_end=1.85, theta_end_front=1.02, noise_amp=0.008, seed=seed + 3,
        )
        skinned(helm, ["head", "neck"], big=True)
        nasal = box("NasalGuard", _v(0, -hr_y * 1.02, head_cz - hr_z * 0.18),
                    (H * 0.013, H * 0.008, H * 0.075), metal_mat, bevel=0.002 * H)
        skinned(nasal, ["head"], big=True)
        strip_subdiv(nasal)
    elif outfit == "fantasy":
        torso_loft("Tunic", hip_z - 0.10 * H, J["shoulder_z"] + 0.030 * H, 1.24, top_mat, torso_providers)
        belt_z = hip_z + 0.09 * H
        _t_belt = clamp01((belt_z - (hip_z - 0.05 * H)) / max(J["shoulder_z"] + 0.035 * H - (hip_z - 0.05 * H), 1e-6))
        _brx, _bry, _bcy = torso_radii(_t_belt)
        belt_rings = []
        for dz in (-0.016 * H, 0.016 * H):
            belt_rings.append(ellipse_ring(_v(0, _bcy, belt_z + dz), _brx * 1.34, _bry * 1.34, radial))
        belt = loft("Belt", belt_rings, belt_mat, cap_start=False, cap_end=False)
        skinned(belt, ["hips", "spine"], big=True)
        buckle = box("BeltBuckle", _v(0, _bcy - _bry * 1.34 - 0.004 * H, belt_z),
                     (H * 0.040, H * 0.012, H * 0.030), gold_mat, bevel=0.003 * H)
        skinned(buckle, ["hips", "spine"], big=True)
        strip_subdiv(buckle)
    elif outfit == "scifi":
        torso_loft("SuitTop", waist_z, J["shoulder_z"] + 0.032 * H, 1.09, top_mat, torso_providers)
        glow_mat = make_material("SuitLight", p["shoe_color"], roughness=0.3,
                                 emission=p["shoe_color"], emission_strength=2.2)
        disc = limb("ChestLight", _v(0, -H * 0.088, H * 0.71), _v(0, -H * 0.098, H * 0.71),
                    H * 0.020, H * 0.020, glow_mat, seg=16)
        skinned(disc, ["chest", "spine"], big=True)
        strip_subdiv(disc)
        pack = box("Backpack", _v(0, H * 0.085, H * 0.70), (H * 0.16, H * 0.055, H * 0.24),
                   bottom_mat, bevel=H * 0.012, bevel_segments=bevel_seg)
        skinned(pack, ["chest", "spine"], big=True)
        strip_subdiv(pack)
    elif outfit == "rogue":
        # Leather tunic with belt, flowing cape and a deep hood.
        torso_loft("RogueTunic", hip_z - 0.20 * H, J["shoulder_z"] + 0.030 * H, 1.30, top_mat, torso_providers)
        belt_z = hip_z + 0.09 * H
        _t_belt = clamp01((belt_z - (hip_z - 0.05 * H)) / max(J["shoulder_z"] + 0.035 * H - (hip_z - 0.05 * H), 1e-6))
        _brx, _bry, _bcy = torso_radii(_t_belt)
        belt_rings = []
        for dz in (-0.016 * H, 0.016 * H):
            belt_rings.append(ellipse_ring(_v(0, _bcy, belt_z + dz), _brx * 1.38, _bry * 1.38, radial))
        belt = loft("RogueBelt", belt_rings, belt_mat, cap_start=False, cap_end=False)
        skinned(belt, ["hips", "spine"], big=True)
        buckle = box("RogueBuckle", _v(0, _bcy - _bry * 1.38 - 0.004 * H, belt_z),
                     (H * 0.036, H * 0.012, H * 0.026), gold_mat, bevel=0.003 * H)
        skinned(buckle, ["hips", "spine"], big=True)
        strip_subdiv(buckle)
        # Cape: open-front shell behind the torso, flaring toward the hem.
        cape_top = J["shoulder_z"] + 0.028 * H
        cape_bot = hip_z - 0.26 * H
        seg_arc = max(radial - 4, 10)
        rings = []
        for i in range(8):
            tt = i / 7
            z = cape_top + (cape_bot - cape_top) * tt
            t_glob = clamp01((z - (hip_z - 0.05 * H)) / max(J["shoulder_z"] + 0.035 * H - (hip_z - 0.05 * H), 1e-6))
            rx, ry, cy = torso_radii(t_glob)
            flare = 1.18 + 0.30 * (tt ** 1.5)
            ring = []
            gap = 1.05
            for k in range(seg_arc + 1):
                a = -math.pi / 2 + gap + (2 * math.pi - 2 * gap) * (k / seg_arc)
                ring.append(_v(math.cos(a) * rx * flare, cy + 0.012 * H + tt * 0.035 * H + math.sin(a) * ry * flare, z))
            rings.append(ring)
        verts, faces, uvs = [], [], []
        cols = seg_arc + 1
        for j, ring in enumerate(rings):
            for i2, pt in enumerate(ring):
                verts.append(pt)
                uvs.append((i2 / seg_arc, j / max(len(rings) - 1, 1)))
        for j in range(len(rings) - 1):
            for i2 in range(seg_arc):
                a0 = j * cols + i2
                faces.append((a0, a0 + cols, a0 + cols + 1, a0 + 1))
        cape = create_mesh("Cape", verts, faces, uvs, bottom_mat, smooth=True)
        bottom_mat.use_backface_culling = False
        skinned(cape, torso_providers, big=True)
        # Shoulder mantle + gold clasp
        mantle = ellipsoid("Mantle", _v(0, H * 0.008, J["shoulder_z"] - 0.012 * H),
                           (H * 0.135, H * 0.095, H * 0.052), bottom_mat,
                           seg=max(radial, 16), rings=max(int(radial * 0.7), 10))
        skinned(mantle, ["chest", "neck"], big=True)
        _t_cl = clamp01((J["shoulder_z"] - 0.045 * H - (hip_z - 0.05 * H)) / max(J["shoulder_z"] + 0.035 * H - (hip_z - 0.05 * H), 1e-6))
        _crx, _cry, _ccy = torso_radii(_t_cl)
        clasp = ellipsoid("CapeClasp", _v(0, _ccy - _cry * 1.20, J["shoulder_z"] - 0.045 * H),
                          (H * 0.020, H * 0.012, H * 0.020), gold_mat,
                          seg=max(radial // 2 + 4, 12), rings=8)
        skinned(clasp, ["chest", "spine"], big=True)
        # Hood: deep rounded cowl, face opening kept clear.
        hood = partial_sphere_cap(
            "Hood", _v(0, hr_y * 0.16, head_cz + hr_z * 0.05),
            (hr_x * 1.26, hr_y * 1.26, hr_z * 1.24), bottom_mat,
            seg=max(radial, 18), rings=max(radial // 2, 8),
            theta_end=2.05, theta_end_front=0.95, noise_amp=0.006, seed=seed + 11,
        )
        skinned(hood, ["head", "neck"], big=True)
    elif outfit == "mage":
        # Long robe: fitted top + straight skirt to mid-shin, gold-banded belt,
        # collar trim and a pointed hat with gold band.
        torso_loft("RobeTop", waist_z, J["shoulder_z"] + 0.030 * H, 1.14, top_mat, torso_providers)
        robe_rings = []
        robe_top_z = hip_z + 0.06 * H
        robe_bot_z = hip_z - 0.40 * H
        for i in range(9):
            tt = i / 8
            z = robe_top_z + (robe_bot_z - robe_top_z) * tt
            rx = H * (0.104 + 0.058 * (tt ** 1.3)) * (0.88 + detail * 0.25)
            robe_rings.append(ellipse_ring(_v(0, 0, z), rx, rx * 0.80, radial))
        robe = loft("Robe", robe_rings, top_mat, cap_start=False, cap_end=False)
        skinned(robe, ["hips", "spine", "thigh.R", "thigh.L"], big=True)
        belt_z = hip_z + 0.10 * H
        _t_belt = clamp01((belt_z - (hip_z - 0.05 * H)) / max(J["shoulder_z"] + 0.035 * H - (hip_z - 0.05 * H), 1e-6))
        _brx, _bry, _bcy = torso_radii(_t_belt)
        belt_rings = []
        for dz in (-0.020 * H, 0.020 * H):
            belt_rings.append(ellipse_ring(_v(0, _bcy, belt_z + dz), _brx * 1.24, _bry * 1.24, radial))
        belt = loft("Sash", belt_rings, gold_mat, cap_start=False, cap_end=False)
        skinned(belt, ["hips", "spine"], big=True)
        collar = ellipsoid("Collar", _v(0, 0, J["shoulder_z"] + 0.012 * H),
                           (H * 0.105, H * 0.078, H * 0.042), bottom_mat,
                           seg=max(radial, 16), rings=max(int(radial * 0.7), 10))
        skinned(collar, ["chest", "neck"], big=True)
        # Pointed hat: wide brim + bent crown + gold band.
        brim = ellipsoid("HatBrim", _v(0, hr_y * 0.04, head_cz + hr_z * 0.74),
                         (hr_x * 2.35, hr_y * 2.35, H * 0.016), top_mat,
                         seg=max(radial, 20), rings=10)
        skinned(brim, ["head", "neck"], big=True)
        crown_rings = []
        hat_h = H * 0.30
        for i in range(6):
            tt = i / 5
            z = head_cz + hr_z * 0.74 + hat_h * tt
            r = hr_x * (1.55 - 1.15 * (tt ** 1.4))
            y_off = hr_y * 0.04 + hr_y * 0.55 * (tt ** 2)
            crown_rings.append(ellipse_ring(_v(0, y_off, z), r, r * 0.92, radial))
        crown = loft("HatCrown", crown_rings, top_mat, cap_start=True, cap_end=True)
        skinned(crown, ["head", "neck"], big=True)
        band_rings = []
        for dz in (0.0, 0.028 * H):
            band_rings.append(ellipse_ring(_v(0, hr_y * 0.04, head_cz + hr_z * 0.74 + dz),
                                           hr_x * 1.60, hr_y * 1.48, radial))
        band = loft("HatBand", band_rings, gold_mat, cap_start=False, cap_end=False)
        skinned(band, ["head", "neck"], big=True)
    else:  # casual / sport / formal
        torso_loft("Shirt", waist_z, J["shoulder_z"] + 0.032 * H, 1.09, top_mat, torso_providers)
        if outfit == "formal":
            jacket_mat = bottom_mat
            # Open-front blazer shell (arc excluding the front wedge).
            rings = []
            seg_arc = max(radial - 4, 10)
            for i in range(7):
                tt = i / 6
                z = hip_z - 0.02 * H + (J["shoulder_z"] + 0.028 * H - (hip_z - 0.02 * H)) * tt
                t_glob = (z - (hip_z - 0.05 * H)) / max(J["shoulder_z"] + 0.035 * H - (hip_z - 0.05 * H), 1e-6)
                rx, ry, cy = torso_radii(clamp01(t_glob))
                ring = []
                gap = 0.62
                for k in range(seg_arc + 1):
                    a = -math.pi / 2 + gap + (2 * math.pi - 2 * gap) * (k / seg_arc)
                    ring.append(_v(math.cos(a) * rx * 1.17, cy + math.sin(a) * ry * 1.17, z))
                rings.append(ring)
            # Build open loft manually (loft() wraps rings — not suitable here).
            verts, faces, uvs = [], [], []
            cols = seg_arc + 1
            for j, ring in enumerate(rings):
                for i2, pt in enumerate(ring):
                    verts.append(pt)
                    uvs.append((i2 / seg_arc, j / max(len(rings) - 1, 1)))
            for j in range(len(rings) - 1):
                for i2 in range(seg_arc):
                    a0 = j * cols + i2
                    faces.append((a0, a0 + 1, a0 + cols + 1, a0 + cols))
            blazer = create_mesh("Blazer", verts, faces, uvs, jacket_mat, smooth=True)
            skinned(blazer, torso_providers, big=True)

    # Hip band: covers trouser tops and the pelvis/shirt junction.
    if outfit != "dress":
        hip_mat = metal_mat if outfit == "armor" else (top_mat if outfit == "scifi" else bottom_mat)
        _hb_y, _hb_z = (hip_outer_x * 0.90, H * 0.088) if outfit == "rogue" else (hip_outer_x * 0.88, H * 0.095)
        hip_band = ellipsoid("HipBand", _v(0, 0, hip_z + 0.012 * H),
                             (hip_outer_x * 1.10, _hb_y, _hb_z), hip_mat,
                             seg=max(radial, 16), rings=max(int(radial * 0.7), 10))
        skinned(hip_band, ["hips", "thigh.R", "thigh.L"], big=True)

    # Sleeves / pants / shoes per outfit
    for side, s in (("R", 1), ("L", -1)):
        shoulder = J[f"shoulder.{side}"]
        elbow = J[f"elbow.{side}"]
        wrist = J[f"wrist.{side}"]
        hip_j = J[f"hip.{side}"]
        knee = J[f"knee.{side}"]
        ankle = J[f"ankle.{side}"]
        arm_prov = [f"upper_arm.{side}"]
        fore_prov = [f"forearm.{side}"]
        leg_prov = [f"thigh.{side}"]
        shin_prov = [f"shin.{side}"]
        # Shells extend slightly past joints so bent limbs overlap, not gape.
        hip_top = hip_j - (knee - hip_j).normalized() * (H * 0.045)
        shoulder_ext = shoulder.lerp(elbow, -0.18)
        knee_ext_thigh = knee.lerp(ankle, 0.10)
        knee_ext_shin = knee.lerp(hip_j, 0.10)
        elbow_ext_upper = elbow.lerp(wrist, 0.12)
        elbow_ext_fore = elbow.lerp(shoulder, 0.12)
        if outfit in ("casual", "sport", "dress"):
            mid = shoulder.lerp(elbow, 0.55)
            shell_limb(f"Sleeve.{side}", side, shoulder_ext, mid, upper_r * 1.32, upper_r * 1.05,
                       top_mat, arm_prov)
        elif outfit == "armor":
            shell_limb(f"Arm.{side}", side, shoulder_ext, elbow_ext_upper, upper_r * 1.30, upper_r * 0.95,
                       metal_mat, arm_prov)
            shell_limb(f"Vambrace.{side}", side, elbow_ext_fore, wrist, fore_r * 1.15, fore_r * 0.75,
                       metal_mat, fore_prov)
        elif outfit == "scifi":
            suit_mat = top_mat
            sleeve_tube = tube_along_points(f"ArmSuit.{side}", [shoulder_ext, elbow, wrist],
                                            [upper_r * 1.36, fore_r * 1.12, fore_r * 0.78], suit_mat, seg=radial)
            skinned(sleeve_tube, [f"upper_arm.{side}", f"forearm.{side}"], big=True)
        elif outfit == "rogue":
            sleeve_tube = tube_along_points(f"SleeveRogue.{side}", [shoulder_ext, elbow, wrist],
                                            [upper_r * 1.55, fore_r * 1.34, fore_r * 0.92], top_mat, seg=radial)
            skinned(sleeve_tube, [f"upper_arm.{side}", f"forearm.{side}"], big=True)
        elif outfit == "mage":
            sleeve_tube = tube_along_points(f"SleeveMage.{side}", [shoulder_ext, elbow, wrist],
                                            [upper_r * 1.62, fore_r * 1.55, fore_r * 1.72], top_mat, seg=radial)
            skinned(sleeve_tube, [f"upper_arm.{side}", f"forearm.{side}"], big=True)
        else:  # formal / fantasy long sleeves
            sleeve_pts = [shoulder_ext, shoulder.lerp(elbow, 0.55), elbow,
                          elbow.lerp(wrist, 0.45), wrist]
            sleeve_tube = tube_along_points(f"SleeveLong.{side}", sleeve_pts,
                                            [upper_r * 1.55, upper_r * 1.36, upper_r * 1.28,
                                             fore_r * 1.20, fore_r * 0.90], top_mat, seg=radial)
            skinned(sleeve_tube, [f"upper_arm.{side}", f"forearm.{side}"], big=True)
        if outfit == "armor":
            pauldron = ellipsoid(f"Pauldron.{side}", shoulder + _v(s * H * 0.012, 0, H * 0.018),
                                 (upper_r * 1.55, upper_r * 1.45, upper_r * 1.15), metal_mat,
                                 seg=max(radial // 2 + 4, 14), rings=10)
            skinned(pauldron, [f"shoulder.{side}", f"upper_arm.{side}", "chest"], big=True)

        # Legwear
        if outfit == "dress":
            pass  # skin legs under skirt
        elif outfit == "sport":
            mid_thigh = hip_j.lerp(knee, 0.52)
            shell_limb(f"Shorts.{side}", side, hip_top, mid_thigh, thigh_r * 1.32, thigh_r * 0.98,
                       bottom_mat, leg_prov)
        elif outfit == "armor":
            shell_limb(f"Cuisse.{side}", side, hip_top, knee_ext_thigh, thigh_r * 1.32, thigh_r * 0.90, metal_mat, leg_prov)
            shell_limb(f"Greave.{side}", side, knee_ext_shin, ankle, thigh_r * 0.68, H * 0.034, metal_mat, shin_prov)
        elif outfit == "scifi":
            leg_tube = tube_along_points(f"LegSuit.{side}", [hip_top, knee, ankle],
                                         [thigh_r * 1.32, thigh_r * 0.86, H * 0.039], top_mat, seg=radial)
            skinned(leg_tube, [f"thigh.{side}", f"shin.{side}"], big=True)
        elif outfit == "fantasy":
            shell_limb(f"Trouser.{side}", side, hip_top, knee_ext_thigh, thigh_r * 1.30, thigh_r * 0.88, bottom_mat, leg_prov)
            shell_limb(f"BootTop.{side}", side, knee_ext_shin, ankle, thigh_r * 0.68, H * 0.036, shoe_mat, shin_prov)
        elif outfit == "rogue":
            shell_limb(f"RogueTrouser.{side}", side, hip_top, knee_ext_thigh, thigh_r * 1.30, thigh_r * 0.88, bottom_mat, leg_prov)
            shell_limb(f"RogueBoot.{side}", side, knee_ext_shin, ankle, thigh_r * 0.70, H * 0.038, belt_mat, shin_prov)
        elif outfit == "mage":
            shell_limb(f"MageBoot.{side}", side, knee_ext_shin, ankle, thigh_r * 0.68, H * 0.036, bottom_mat, shin_prov)
        else:
            leg_tube = tube_along_points(f"Trouser.{side}", [hip_top, knee, ankle],
                                         [thigh_r * 1.30, thigh_r * 0.84, H * 0.039], bottom_mat, seg=radial)
            skinned(leg_tube, [f"thigh.{side}", f"shin.{side}"], big=True)

        # Shoes / boots bigger than the bare foot
        shoe = box(f"Shoe.{side}", ankle + _v(0, -H * 0.048, -H * 0.022),
                   (H * 0.062, H * 0.142, H * 0.048), shoe_mat,
                   bevel=H * 0.012, bevel_segments=bevel_seg)
        skinned(shoe, [f"foot.{side}"], big=True)
        if outfit == "dress":
            heel = box(f"Heel.{side}", ankle + _v(0, H * 0.012, -H * 0.045),
                       (H * 0.016, H * 0.020, H * 0.035), shoe_mat, bevel=0.002 * H)
            skinned(heel, [f"foot.{side}"], big=True)
            strip_subdiv(heel)

    return arm, J


def dbest(tex_size):
    return tex_size >= 1024


def animate_humanoid(arm, clip, params, fps):
    """Keyframing procedural clips onto a humanoid rig (shared with robot)."""
    H = params.get("height", 1.75)
    durations = {
        "idle": (4.0, 1), "walk": (2.4, 3), "run": (2.0, 4), "wave": (2.4, 3),
        "jump": (1.5, 1), "dance": (4.0, 4), "sit": (3.0, 1), "talk": (4.0, 2),
    }
    duration, cycles = durations.get(clip, (4.0, 1))
    total_frames = max(int(round(duration * fps)) + 1, 2)
    prepare_action(arm, clip)
    reset_pose(arm)

    def pose_at(t):
        """t in [0,1) -> (rotations dict bone->(x,y,z), root_loc (x,y,z))"""
        rot = {}
        root = [0.0, 0.0, 0.0]

        def setb(name, x=0.0, y=0.0, z=0.0):
            rot[name] = (x, y, z)

        p = 2 * math.pi * cycles * t
        if clip == "idle":
            setb("chest", x=0.035 * math.sin(p))
            setb("head", x=0.03 * math.sin(p + 0.6), y=0.07 * math.sin(p * 0.5 + 1.0), z=0.03 * math.sin(p * 0.5))
            setb("upper_arm.R", x=0.05 * math.sin(p), z=0.10)
            setb("upper_arm.L", x=0.05 * math.sin(p + 0.4), z=-0.10)
            setb("forearm.R", x=0.10)
            setb("forearm.L", x=0.10)
            root[1] = 0.004 * H * math.sin(p)
        elif clip in ("walk", "run"):
            amp = 0.55 if clip == "walk" else 0.95
            knee_amp = 0.85 if clip == "walk" else 1.45
            lean = 0.06 if clip == "walk" else 0.20
            for side, phase, s in (("L", 0.0, -1), ("R", math.pi, 1)):
                thigh_x = amp * math.sin(p + phase)
                swing = max(0.0, math.sin(p + phase - 0.7))
                shin_x = -0.08 - knee_amp * swing
                setb(f"thigh.{side}", x=thigh_x, z=s * 0.03)
                setb(f"shin.{side}", x=shin_x)
                setb(f"foot.{side}", x=-(thigh_x + shin_x) * 0.35)
                setb(f"upper_arm.{side}", x=-thigh_x * (0.75 if clip == "walk" else 1.0), z=s * 0.09)
                bend = 0.30 if clip == "walk" else 1.05
                setb(f"forearm.{side}", x=bend)
            setb("chest", x=lean + 0.03 * math.sin(2 * p), y=0.08 * math.sin(p))
            setb("head", x=-lean * 0.6, y=-0.05 * math.sin(p))
            setb("hips", y=-0.05 * math.sin(p), z=0.045 * math.sin(p))
            bob = (0.012 if clip == "walk" else 0.030) * H
            root[1] = -bob * abs(math.cos(p))
        elif clip == "wave":
            setb("upper_arm.R", x=2.55, z=0.55)
            setb("forearm.R", x=0.30, z=0.42 * math.sin(2 * p))
            setb("hand.R", z=0.35 * math.sin(2 * p + 0.4))
            setb("upper_arm.L", x=0.06 * math.sin(p), z=-0.12)
            setb("forearm.L", x=0.18)
            setb("head", x=0.05, z=0.10)
            setb("chest", x=0.04 * math.sin(p))
            root[1] = 0.005 * H * math.sin(p)
        elif clip == "jump":
            # tau in seconds-ish (t scaled by duration)
            tau = t * duration
            def bump(center, width, amp):
                return amp * math.exp(-(((tau - center) / width) ** 2))
            crouch = bump(0.22, 0.14, 1.0) + bump(0.95, 0.14, 1.0)
            air = bump(0.58, 0.20, 1.0)
            root[1] = H * (0.20 * air - 0.075 * crouch)
            root[2] = -0.01 * H * crouch
            for side in ("R", "L"):
                setb(f"thigh.{side}", x=0.75 * crouch - 0.10 * air)
                setb(f"shin.{side}", x=-1.05 * crouch - 0.55 * air)
                setb(f"foot.{side}", x=0.3 * crouch - 0.2 * air)
                setb(f"upper_arm.{side}",
                     x=-0.55 * crouch + 2.65 * air,
                     z=(0.12 if side == "R" else -0.12) * (0.4 + air))
                setb(f"forearm.{side}", x=0.25 + 0.15 * crouch - 0.10 * air)
            setb("chest", x=0.30 * crouch - 0.08 * air)
            setb("head", x=-0.12 * crouch + 0.05 * air)
            setb("hips", x=0.18 * crouch)
        elif clip == "dance":
            beat = 2 * p  # 8 beats over the clip (cycles=4 p-based bounces x2)
            setb("hips", y=0.18 * math.sin(p), z=0.14 * math.sin(2 * p))
            setb("chest", x=0.08 + 0.05 * math.sin(beat), y=0.26 * math.sin(p + 0.5))
            setb("head", x=0.08 * math.sin(beat + 1.0), z=0.12 * math.sin(p))
            bounce = abs(math.sin(math.pi * cycles * 2 * t))
            for side, s, ph in (("R", 1, 0.0), ("L", -1, math.pi)):
                raise_amt = 0.55 + 0.55 * (0.5 + 0.5 * math.sin(p + ph))
                setb(f"upper_arm.{side}", x=raise_amt * 1.7, z=s * (0.35 + 0.45 * raise_amt))
                setb(f"forearm.{side}", x=0.45 + 0.35 * math.sin(beat + ph), z=s * 0.20 * math.sin(beat))
                setb(f"thigh.{side}", x=0.14 * math.sin(beat + ph), z=s * (0.06 + 0.06 * math.sin(p + ph)))
                setb(f"shin.{side}", x=-0.18 - 0.22 * max(0.0, math.sin(beat + ph)))
            root[1] = -0.018 * H + 0.022 * H * bounce
        elif clip == "sit":
            blend_in = smoothstep(min(t / 0.12, 1.0))
            blend_out = 1.0 - smoothstep(min(max((t - 0.90) / 0.10, 0.0), 1.0))
            s = min(blend_in, blend_out) if t > 0.901 else blend_in
            for side in ("R", "L"):
                setb(f"thigh.{side}", x=1.32 * s)
                setb(f"shin.{side}", x=-1.24 * s)
                setb(f"foot.{side}", x=-0.08 * s)
                setb(f"upper_arm.{side}", x=0.38 * s, z=(0.10 if side == "R" else -0.10))
                setb(f"forearm.{side}", x=(0.22 + 0.55) * s)
            setb("chest", x=0.10 * s + 0.025 * math.sin(2 * math.pi * cycles * t))
            setb("head", x=0.06 * s + 0.02 * math.sin(2 * math.pi * cycles * t + 0.5))
            setb("hips", x=0.05 * s)
            root[1] = -0.045 * H * s + 0.003 * H * math.sin(2 * math.pi * cycles * t) * s
        elif clip == "talk":
            setb("head", x=0.06 * math.sin(p * 2) + 0.03, y=0.10 * math.sin(p * 0.5), z=0.04 * math.sin(p))
            setb("chest", x=0.04 * math.sin(p * 2))
            setb("upper_arm.R", x=0.45 + 0.18 * math.sin(p * 1.5), z=0.28)
            setb("forearm.R", x=0.85 + 0.28 * math.sin(p * 3.0 + 0.8))
            setb("upper_arm.L", x=0.08 * math.sin(p), z=-0.14)
            setb("forearm.L", x=0.30)
            setb("hand.R", x=0.2 * math.sin(p * 3.0 + 1.2))
            root[1] = 0.004 * H * math.sin(p * 2)
        return rot, tuple(root)

    step = 3
    frames = list(range(1, total_frames + 1, step))
    if frames[-1] != total_frames:
        frames.append(total_frames)
    for frame in frames:
        t = (frame - 1) / max(total_frames - 1, 1)
        rot, root = pose_at(t)
        reset_pose(arm)
        for bone_name, eul in rot.items():
            key_pose(arm, bone_name, frame, rot=eul)
        key_pose(arm, "hips", frame, loc=root)
    if params.get("root_motion") and clip in ("walk", "run"):
        per_cycle = 0.85 if clip == "walk" else 1.7  # metres per gait cycle, in units of H
        keyframe_armature_travel(arm, total_frames, H * per_cycle * cycles)
    bpy.context.scene.frame_set(1)
    return duration


def build(recipe, cfg):
    """Generator entry point used by generate.py. Returns the armature."""
    p = recipe["params"]
    clip = recipe["animation"]["clip"]
    fps = recipe["animation"]["fps"]
    arm, _J = build_character_meshes(p, cfg, recipe["seed"])
    animate_humanoid(arm, clip, p, fps)
    return arm
