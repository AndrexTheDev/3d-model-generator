"""Procedural quadruped creature generator with spine/tail/leg rigging and
procedural trot/gallop/idle/sit animation."""

from __future__ import annotations

import math

import bpy
from mathutils import Vector

from common import (
    assign_weights,
    bone_provider,
    build_armature,
    cone_at,
    create_mesh,
    ellipsoid,
    key_pose,
    keyframe_armature_travel,
    limb,
    loft,
    make_material,
    prepare_action,
    reset_pose,
    set_seed,
    strip_subdiv,
    skin,
    tube_along_points,
)
from humanoid import FRONT


def _v(x, y, z):
    return Vector((float(x), float(y), float(z)))


def build(recipe, cfg):
    p = recipe["params"]
    seed = recipe["seed"]
    rng = set_seed(seed)
    size = p["size"]          # body length-ish scale in meters
    bulk = p["bulk"]
    tex_size = cfg["texture"]
    radial = cfg["radial"]
    subdiv = cfg["subdiv"]

    body_len = size * 1.35
    body_r = size * (0.30 + bulk * 0.10)
    leg_len_total = size * (0.45 + p["leg_length"] * 0.55)
    body_z = leg_len_total + body_r * 0.72
    neck_len = size * (0.22 + p["neck_length"] * 0.38)
    tail_len = size * (0.25 + p["tail_length"] * 0.85)
    tail_style = p.get("tail_style", "long")
    tail_len *= {"none": 0.06, "short": 0.45}.get(tail_style, 1.0)

    hips_p = _v(0, body_len * 0.22, body_z)
    chest_p = _v(0, -body_len * 0.26, body_z + body_r * 0.08)
    neck_base = _v(0, -body_len * 0.38, body_z + body_r * 0.30)
    neck_dir = _v(0, -0.82, 0.55).normalized()
    head_base = neck_base + neck_dir * neck_len
    head_center = head_base + _v(0, -size * 0.10, size * 0.02)
    hr = size * 0.17 * p["head_size"]

    def B(name, parent, head, tail, pref=(0, 0, 1)):
        return {"name": name, "parent": parent, "head": head, "tail": tail, "pref_z": Vector(pref)}

    bones = [
        B("hips", None, hips_p + _v(0, body_len * 0.10, 0), hips_p),
        B("spine", "hips", hips_p, chest_p),
        B("chest", "spine", chest_p, neck_base),
        B("neck", "chest", neck_base, head_base),
        B("head", "neck", head_base, head_center + _v(0, -hr * 0.7, -hr * 0.2)),
    ]
    J = {"hips": hips_p, "chest": chest_p, "neck_base": neck_base,
         "head_base": head_base, "head_center": head_center, "body_z": body_z}
    leg_tips = {}
    for leg_name, sx, sy in (("front.R", 1, -1), ("front.L", -1, -1), ("back.R", 1, 1), ("back.L", -1, 1)):
        side = leg_name.split(".")[1]
        front = sy < 0
        hip_p = _v(sx * body_r * 0.62, (chest_p.y if front else hips_p.y) + (size * 0.04 if front else -size * 0.03),
                   body_z - body_r * 0.35)
        knee_p = _v(sx * body_r * 0.66, hip_p.y + (size * 0.05 if front else -size * 0.10),
                    body_z * 0.52)
        ankle_p = _v(sx * body_r * 0.62, hip_p.y + size * 0.01, body_r * 0.22)
        paw_p = ankle_p + _v(0, -size * 0.10, -body_r * 0.10)
        if front:
            upper, lower, foot = f"leg_front_upper.{side}", f"leg_front_lower.{side}", f"foot_front.{side}"
        else:
            upper, lower, foot = f"leg_back_upper.{side}", f"leg_back_lower.{side}", f"foot_back.{side}"
        parent_upper = "chest" if front else "hips"
        bones += [
            B(upper, parent_upper, hip_p, knee_p, pref=(0, -1, 0)),
            B(lower, upper, knee_p, ankle_p, pref=(0, -1, 0)),
            B(foot, lower, ankle_p, paw_p, pref=(0, 0, 1)),
        ]
        J[upper] = (hip_p, knee_p)
        J[lower] = (knee_p, ankle_p)
        J[foot] = (ankle_p, paw_p)
        leg_tips[leg_name] = paw_p
    # Tail: 3 bones curving up/back from hips (+Y is rear)
    tail_pts = [hips_p + _v(0, body_r * 0.85, body_r * 0.42)]
    for i in range(3):
        tt = (i + 1) / 3
        tail_pts.append(tail_pts[0] + _v(0, tail_len * 0.55 * tt, tail_len * 0.42 * tt * (1 - tt * 0.35)))
    tail_names = ["tail.1", "tail.2", "tail.3"]
    prev = "hips"
    for i, name in enumerate(tail_names):
        bones.append(B(name, prev, tail_pts[i], tail_pts[i + 1], pref=(1, 0, 0)))
        prev = name
    J["tail_pts"] = tail_pts

    # Wings (optional): one bone per side from the shoulder blades outward.
    wings = p.get("wings", "none")
    wing_span = {"none": 0.0, "small": size * 0.55, "large": size * 0.95}.get(wings, 0.0)
    wing_J = {}
    if wings != "none":
        for side_name, s in (("R", 1), ("L", -1)):
            base = _v(s * body_r * 0.32, chest_p.y + size * 0.04, body_z + body_r * 0.66)
            tip = base + _v(s * wing_span, size * 0.16, wing_span * 0.34)
            bones.append(B(f"wing.{side_name}", "chest", base, tip, pref=(0, 0, 1)))
            wing_J[side_name] = (base, tip)
    J["wings"] = wing_J

    arm = build_armature("CreatureRig", bones)
    by_name = {b["name"]: b for b in bones}

    def prov(names, scale=1.0):
        out = []
        for n in names:
            bd = by_name[n]
            r = body_r * (0.85 * scale)
            if n.startswith("leg") or n.startswith("foot"):
                r = size * 0.16 * scale
            if n in ("neck", "head"):
                r = hr * (1.5 if n == "head" else 1.1) * scale
            if n.startswith("tail"):
                r = size * 0.12 * scale
            out.append(bone_provider(n, bd["head"], bd["tail"], r))
        return out

    def sk(obj, names, big=False):
        assign_weights(obj, prov(names, 1.25 if big else 1.0))
        skin(obj, arm, subdiv)
        return obj

    fur = make_material("Fur", p["fur_color"], roughness=0.85, texture_kind="fabric",
                        texture_size=tex_size, seed=seed + 7, make_normal=tex_size >= 1024)
    belly = make_material("Belly", p["belly_color"], roughness=0.9, texture_kind="fabric",
                          texture_size=max(tex_size // 2, 256), seed=seed + 13)
    dark = make_material("NoseDark", "#26201d", roughness=0.45)
    eye_mat = make_material("CreatureEye", "#191410", roughness=0.15)
    horn_mat = make_material("Horn", "#d8cbb2", roughness=0.5)
    spike_mat = make_material("Spike", "#5d5244", roughness=0.6)

    # Body loft along Y (rear +Y to front -Y)
    rings = []
    ring_defs = [
        (body_len * 0.46, 0.55), (body_len * 0.30, 0.88), (body_len * 0.10, 1.0),
        (-body_len * 0.10, 0.98 + bulk * 0.08), (-body_len * 0.28, 0.92), (-body_len * 0.40, 0.70),
    ]
    for y, sc in ring_defs:
        ring = []
        for i in range(radial):
            a = 2 * math.pi * i / radial
            # Slightly flattened belly
            rx = math.cos(a) * body_r * sc
            rz = math.sin(a) * body_r * sc * 0.92
            if rz < 0:
                rz *= 1.06
            ring.append(_v(rx, y, body_z + rz - (body_r * 0.10 if rz < 0 and abs(y) < body_len * 0.15 else 0)))
        rings.append(ring)
    body = loft("Body", rings, fur)
    sk(body, ["hips", "spine", "chest"])
    # Belly patch
    belly_obj = ellipsoid("BellyPatch", _v(0, -body_len * 0.02, body_z - body_r * 0.62),
                          (body_r * 0.62, body_len * 0.30, body_r * 0.55), belly,
                          seg=max(radial // 2, 12), rings=10)
    sk(belly_obj, ["hips", "spine", "chest"], big=True)
    # Chest mane/rump volume
    rump = ellipsoid("Rump", _v(0, body_len * 0.24, body_z + body_r * 0.05),
                     (body_r * 0.88, body_len * 0.20, body_r * 0.86), fur,
                     seg=max(radial // 2, 12), rings=10)
    sk(rump, ["hips", "spine"])

    # Neck + head
    neck_obj = limb("Neck", neck_base + _v(0, size * 0.05, -body_r * 0.1),
                    head_base + _v(0, size * 0.05, 0), body_r * 0.62, body_r * 0.48, fur, seg=radial)
    sk(neck_obj, ["chest", "neck", "head"])
    head_obj = ellipsoid("Head", head_center, (hr * 0.92, hr * 1.12, hr * 0.95), fur,
                         seg=max(radial, 16), rings=max(int(radial * 0.75), 10))
    sk(head_obj, ["neck", "head"])
    # Snout (tapered tube forward/-Y and slightly down)
    snout_base = head_center + _v(0, -hr * 1.0, -hr * 0.18)
    snout_tip = head_center + _v(0, -hr * 2.05, -hr * 0.34)
    snout = tube_along_points("Snout", [head_center + _v(0, -hr * 0.4, -hr * 0.10), snout_base, snout_tip],
                              [hr * 0.62, hr * 0.52, hr * 0.34], fur, seg=max(radial // 2, 10))
    sk(snout, ["head", "neck"])
    nose = ellipsoid("Nose", snout_tip + _v(0, -hr * 0.12, -hr * 0.05),
                     (hr * 0.30, hr * 0.20, hr * 0.22), dark, seg=12, rings=8)
    sk(nose, ["head"])
    # Eyes
    for side, s in (("R", 1), ("L", -1)):
        eye = ellipsoid(f"Eye.{side}", head_center + _v(s * hr * 0.58, -hr * 0.78, hr * 0.22),
                        (hr * 0.16,) * 3, eye_mat, seg=12, rings=8)
        sk(eye, ["head"])
        strip_subdiv(eye)
        # Ears
        if p["ears"] == "pointy":
            base = head_center + _v(s * hr * 0.52, hr * 0.18, hr * 0.72)
            ear = cone_at(f"Ear.{side}", base, _v(s * 0.35, 0.15, 1.0), hr * 0.95, hr * 0.30, fur, seg=10)
            sk(ear, ["head"])
        elif p["ears"] == "floppy":
            ear = ellipsoid(f"Ear.{side}", head_center + _v(s * hr * 0.92, hr * 0.10, -hr * 0.10),
                            (hr * 0.22, hr * 0.42, hr * 0.78), fur, seg=12, rings=10)
            sk(ear, ["head", "neck"])
        elif p["ears"] == "round":
            ear = ellipsoid(f"Ear.{side}", head_center + _v(s * hr * 0.66, hr * 0.28, hr * 0.62),
                            (hr * 0.30, hr * 0.16, hr * 0.30), fur, seg=12, rings=8)
            sk(ear, ["head"])
    # Horns / antlers
    def curved_horn(name, base, length, radius, curl, side_sign):
        pts, radii = [], []
        for i in range(5):
            tt = i / 4
            pts.append(base + _v(side_sign * length * 0.30 * tt, length * 0.28 * tt,
                                 length * (tt - curl * tt * tt)))
            radii.append(radius * (1 - tt * 0.82))
        horn = tube_along_points(name, pts, radii, horn_mat, seg=max(radial // 3, 8))
        return sk(horn, ["head"])
    if p["horns"] == "small":
        for side, s in (("R", 1), ("L", -1)):
            curved_horn(f"Horn.{side}", head_center + _v(s * hr * 0.45, hr * 0.25, hr * 0.72),
                        hr * 1.5, hr * 0.16, 0.45, s)
    elif p["horns"] == "large":
        for side, s in (("R", 1), ("L", -1)):
            curved_horn(f"Horn.{side}", head_center + _v(s * hr * 0.48, hr * 0.30, hr * 0.68),
                        hr * 3.1, hr * 0.20, 0.62, s)
    elif p["horns"] == "antlers":
        for side, s in (("R", 1), ("L", -1)):
            base = head_center + _v(s * hr * 0.42, hr * 0.30, hr * 0.70)
            main_pts = [base,
                        base + _v(s * hr * 0.5, hr * 0.4, hr * 1.3),
                        base + _v(s * hr * 1.1, hr * 0.7, hr * 2.4),
                        base + _v(s * hr * 1.7, hr * 0.9, hr * 3.2)]
            antler = tube_along_points(f"Antler.{side}", main_pts,
                                       [hr * 0.13, hr * 0.10, hr * 0.07, hr * 0.03], horn_mat, seg=8)
            sk(antler, ["head"])
            for bi, tt in enumerate((0.35, 0.62)):
                mid = main_pts[1].lerp(main_pts[2], tt) if bi else main_pts[0].lerp(main_pts[1], 0.6)
                tine = cone_at(f"AntlerTine.{side}.{bi}", mid, _v(s * 0.5, -0.2, 1.0), hr * 0.95, hr * 0.07, horn_mat, seg=8)
                sk(tine, ["head"])
    # Spikes along the spine
    if p["spikes"] > 0.05:
        count = int(3 + p["spikes"] * 7)
        for i in range(count):
            tt = i / max(count - 1, 1)
            y = body_len * 0.34 - tt * body_len * 0.72
            z = body_z + body_r * (0.95 - abs(tt - 0.45) * 0.5)
            spike = cone_at(f"Spike.{i}", _v(0, y, z - body_r * 0.18), _v(0, 0.28, 1.0),
                            size * (0.10 + p["spikes"] * 0.14) * (1 - abs(tt - 0.4) * 0.5),
                            size * 0.045, spike_mat, seg=max(radial // 2, 8))
            sk(spike, ["hips", "spine", "chest"])

    # Mane: flattened ridge segments along the neck/back top.
    mane_style = p.get("mane", "none")
    if mane_style != "none":
        mane_long = mane_style == "long"
        mane_n = 9 if mane_long else 6
        _fc = p["fur_color"].lstrip("#")
        _dark = "#" + "".join(f"{int(int(_fc[i:i + 2], 16) * 0.5):02x}" for i in (0, 2, 4))
        mane_mat = make_material("Mane", _dark, roughness=0.85, texture_kind="fabric",
                                 texture_size=max(tex_size // 2, 256), seed=seed + 21)
        for i in range(mane_n):
            tt = i / max(mane_n - 1, 1)
            y = -body_len * 0.34 + tt * body_len * (0.46 if mane_long else 0.24)
            z = body_z + body_r * (0.98 - tt * 0.12) + size * 0.04
            r_scale = (1.18 - tt * 0.5) * (1.15 if mane_long else 0.8)
            seg_mane = ellipsoid(
                f"Mane.{i}", _v(0, y, z - size * 0.08),
                (size * 0.034, size * 0.13, size * 0.13 * r_scale),
                mane_mat, seg=max(radial // 2, 10), rings=10)
            sk(seg_mane, ["head", "neck", "chest", "spine"], big=True)

    # Wings: membrane loft between the arm bone, a rear strut point and a
    # trailing-edge midpoint (thin double-sided sheet, skinned to the wing bone).
    if wings != "none":
        wing_mat = make_material(f"{name}_wing", p["fur_color"], roughness=0.65)
        # Thin membrane: render both faces (also exported as glTF doubleSided).
        wing_mat.use_backface_culling = False
        for side_name, s in (("R", 1), ("L", -1)):
            base, tip = wing_J[side_name]
            back = base + _v(s * wing_span * 0.55, 0, -body_len * 0.24)
            trail = tip + _v(0, -size * 0.06, -body_len * 0.30)
            n_seg = 7
            verts, faces = [], []
            for i in range(n_seg + 1):
                tt = i / n_seg
                lead = base.lerp(tip, tt)
                edge = Vector((float(lead.x), float(lead.y), float(lead.z))).lerp(
                    Vector((float(back.x), float(back.y), float(back.z))), (1 - tt) * 0.85
                )
                edge = edge.lerp(Vector((float(trail.x), float(trail.y), float(trail.z))), tt * 0.55)
                verts.append((edge.x, edge.y, edge.z))
                verts.append((lead.x, lead.y, lead.z))
            for i in range(n_seg):
                a, b = 2 * i, 2 * i + 1
                faces.append((a, a + 2, b + 2, b))
            wing = create_mesh(f"{name}_wing_{side_name}", verts, faces, mat=wing_mat)
            sk(wing, [f"wing.{side_name}"])
            strip_subdiv(wing)

    # Legs + paws + toes
    for leg_name in ("front.R", "front.L", "back.R", "back.L"):
        side = leg_name.split(".")[1]
        front = leg_name.startswith("front")
        upper_name = f"leg_{'front' if front else 'back'}_upper.{side}"
        lower_name = f"leg_{'front' if front else 'back'}_lower.{side}"
        foot_name = f"foot_{'front' if front else 'back'}.{side}"
        hip_p, knee_p = J[upper_name]
        knee2, ankle_p = J[lower_name]
        ankle2, paw_p = J[foot_name]
        upper_r = size * (0.13 + bulk * 0.05) * (1.25 if not front else 1.0)
        # Overlap segments generously: Subdivision shrinks free end caps,
        # so butt-jointed segments show a gap at knee/ankle.
        upper_dir = (knee_p - hip_p).normalized()
        knee_over = knee_p + upper_dir * (upper_r * 0.55)
        lower = limb(f"LegLower.{leg_name}", knee_p - upper_dir * (upper_r * 0.45), paw_p,
                     upper_r * 0.58, size * 0.062, fur, seg=max(radial // 2 + 4, 10))
        sk(lower, [lower_name])
        upper = limb(f"LegUpper.{leg_name}", hip_p, knee_over, upper_r, upper_r * 0.62, fur,
                     seg=max(radial // 2 + 4, 10), bulge=0.12)
        sk(upper, [upper_name])
        paw = ellipsoid(f"Paw.{leg_name}", paw_p + _v(0, -size * 0.015, -size * 0.012),
                        (size * 0.10, size * 0.15, size * 0.085), fur, seg=12, rings=8)
        sk(paw, [foot_name], big=True)
        if cfg["detail"] >= 0.5:
            for ti in range(3):
                off = (ti - 1) * size * 0.045
                toe_base = paw_p + _v(off, -size * 0.10, -size * 0.02)
                toe = cone_at(f"Toe.{leg_name}.{ti}", toe_base, _v(off * 4, -1.0, -0.25),
                              size * 0.055, size * 0.016, dark, seg=8)
                sk(toe, [foot_name])

    # Tail (tapered tube over the tail bone points)
    if tail_style == "club":
        tail_radii = [size * 0.075, size * 0.068, size * 0.082, size * 0.105]
        tip_radii = (size * 0.10, size * 0.10, size * 0.10)
    elif tail_style == "spade":
        tail_radii = [size * 0.075, size * 0.062, size * 0.048, size * 0.030]
        tip_radii = (size * 0.090, size * 0.055, size * 0.018)  # flat wide blade (x-wide, z-thin)
    elif tail_style == "none":
        tail_radii = [size * 0.04, size * 0.03, size * 0.02, size * 0.01]
        tip_radii = (size * 0.02,) * 3
    else:
        tail_radii = [size * 0.075, size * 0.062, size * 0.045, size * 0.020]
        tip_radii = (size * 0.045,) * 3
    tail = tube_along_points("Tail", tail_pts, tail_radii, fur, seg=max(radial // 2, 10))
    sk(tail, ["hips", "tail.1", "tail.2", "tail.3"], big=True)
    tail_tip = ellipsoid("TailTip", tail_pts[-1], tip_radii, belly, seg=10, rings=8)
    sk(tail_tip, ["tail.3"])

    # ------------------------------ Animation ----------------------------- #
    clip = recipe["animation"]["clip"]
    fps = recipe["animation"]["fps"]
    durations = {"idle": (4.0, 1), "walk": (2.0, 4), "run": (1.6, 4), "sit": (3.0, 1), "jump": (1.4, 1)}
    duration, cycles = durations.get(clip, (4.0, 1))
    total_frames = max(int(round(duration * fps)) + 1, 2)
    prepare_action(arm, clip)
    reset_pose(arm)

    def leg_pose(name_upper, name_lower, swing, bend):
        # Leg bones point down with pref_z = front(-Y): local X ~ -world X.
        # Swing forward = local +X (as in humanoid), knee bend back = local -X.
        return (swing, 0.0, 0.0), (bend, 0.0, 0.0)

    for frame in range(1, total_frames + 1, 2):
        t = (frame - 1) / max(total_frames - 1, 1)
        p6 = 2 * math.pi * cycles * t
        reset_pose(arm)
        rot = {}
        root_loc = (0.0, 0.0, 0.0)
        if clip == "idle":
            rot["chest"] = (0.02 * math.sin(p6), 0, 0.02 * math.sin(p6 + 1))
            rot["neck"] = (0.05 * math.sin(p6 + 0.7), 0.06 * math.sin(p6 * 0.5), 0)
            rot["head"] = (0.04 * math.sin(p6 + 1.2), 0.10 * math.sin(p6 * 0.5 + 0.8), 0)
            rot["tail.1"] = (0, 0, 0.16 * math.sin(p6))
            rot["tail.2"] = (0, 0, 0.22 * math.sin(p6 - 0.7))
            rot["tail.3"] = (0, 0, 0.28 * math.sin(p6 - 1.4))
            root_loc = (0.0, 0.0, 0.004 * size * math.sin(p6))
            # hips bone local Y is along -Y world? Its head->tail points -Y,
            # so location.y offset moves along body axis; z offset is up-ish.
            root_loc = (0.0, 0.0, 0.004 * size * math.sin(p6))
        elif clip in ("walk", "run"):
            amp = 0.42 if clip == "walk" else 0.62
            bend_amp = 0.55 if clip == "walk" else 0.95
            # Trot: diagonal pairs (front.R+back.L) vs (front.L+back.R).
            phases = {"front.R": 0.0, "back.L": 0.0, "front.L": math.pi, "back.R": math.pi}
            if clip == "run":  # gallop: front pair, then back pair
                phases = {"front.R": 0.25, "front.L": -0.25, "back.R": math.pi + 0.25, "back.L": math.pi - 0.25}
            for leg_name, phase in phases.items():
                side = leg_name.split(".")[1]
                front = leg_name.startswith("front")
                uname = f"leg_{'front' if front else 'back'}_upper.{side}"
                lname = f"leg_{'front' if front else 'back'}_lower.{side}"
                swing = amp * math.sin(p6 + phase)
                bend = -0.10 - bend_amp * max(0.0, math.sin(p6 + phase - 0.8)) * (0.8 if front else 1.15)
                up_rot, low_rot = leg_pose(uname, lname, swing, bend)
                rot[uname] = up_rot
                rot[lname] = low_rot
            flex = 0.07 if clip == "run" else 0.03
            rot["spine"] = (flex * math.sin(p6), 0, 0)
            rot["chest"] = (flex * math.sin(p6 + 0.5), 0, 0)
            rot["neck"] = (-flex * 1.4 * math.sin(p6 + 0.5), 0, 0)
            rot["head"] = (0.04 * math.sin(p6 + 1.1), 0, 0)
            rot["tail.1"] = (0.10 * math.sin(p6), 0, 0.10 * math.sin(p6 * 0.5))
            rot["tail.2"] = (0.14 * math.sin(p6 - 0.6), 0, 0.12 * math.sin(p6 * 0.5 - 0.5))
            rot["tail.3"] = (0.18 * math.sin(p6 - 1.2), 0, 0.14 * math.sin(p6 * 0.5 - 1.0))
            bob = 0.018 * size if clip == "walk" else 0.035 * size
            root_loc = (0.0, 0.0, -bob * abs(math.sin(p6)) + (bob * 0.5 if clip == "run" else 0.0))
        elif clip == "sit":
            blend_in = min(t / 0.15, 1.0)
            from common import smoothstep as _ss
            s = _ss(blend_in) * (1.0 - _ss(min(max((t - 0.88) / 0.12, 0.0), 1.0)))
            for side in ("R", "L"):
                rot[f"leg_back_upper.{side}"] = (0.95 * s, 0, 0)
                rot[f"leg_back_lower.{side}"] = (-1.05 * s, 0, 0)
                rot[f"leg_front_upper.{side}"] = (-0.06 * s, 0, 0)
                rot[f"leg_front_lower.{side}"] = (0.05 * s, 0, 0)
            rot["chest"] = (-0.42 * s, 0, 0)   # rear down / chest up (approx via spine bend)
            rot["spine"] = (-0.30 * s, 0, 0)
            rot["neck"] = (0.35 * s + 0.03 * math.sin(p6), 0.05 * math.sin(p6 * 0.5), 0)
            rot["head"] = (0.03 * math.sin(p6 + 1.0), 0.08 * math.sin(p6 * 0.5 + 0.5), 0)
            rot["tail.1"] = (0.3 * s, 0, 0.12 * math.sin(p6))
            rot["tail.2"] = (0.35 * s, 0, 0.16 * math.sin(p6 - 0.7))
            rot["tail.3"] = (0.4 * s, 0, 0.2 * math.sin(p6 - 1.4))
            root_loc = (0.0, 0.0, -body_r * 0.42 * s)
        elif clip == "jump":
            # Crouch -> launch -> airborne tuck -> landing absorption.
            # Keyframe table: (t, front_up, front_low, back_up, back_low, pitch, height)
            _keys = [
                (0.00, 0.00, -0.08, 0.00, -0.08, 0.00, 0.00),
                (0.22, 0.38, -0.62, 0.34, -0.55, 0.14, -0.05),
                (0.45, 0.72, -0.18, -0.72, 0.28, -0.22, 0.85),
                (0.68, 0.55, -0.85, -0.30, -0.55, -0.05, 0.55),
                (0.85, 0.30, -0.50, 0.25, -0.45, 0.12, -0.04),
                (1.00, 0.00, -0.08, 0.00, -0.08, 0.00, 0.00),
            ]
            def _interp(tt):
                for i in range(len(_keys) - 1):
                    a, b = _keys[i], _keys[i + 1]
                    if a[0] <= tt <= b[0]:
                        u = (tt - a[0]) / max(b[0] - a[0], 1e-6)
                        u = u * u * (3 - 2 * u)
                        return tuple(a[j] + (b[j] - a[j]) * u for j in range(1, 7))
                return _keys[-1][1:]
            fu, fl, bu, bl, pitch, hgt = _interp(t)
            for side in ("R", "L"):
                rot[f"leg_front_upper.{side}"] = (fu, 0, 0)
                rot[f"leg_front_lower.{side}"] = (fl, 0, 0)
                rot[f"leg_back_upper.{side}"] = (bu, 0, 0)
                rot[f"leg_back_lower.{side}"] = (bl, 0, 0)
            rot["spine"] = (pitch * 0.6, 0, 0)
            rot["chest"] = (pitch, 0, 0)
            rot["neck"] = (-pitch * 0.8, 0, 0)
            rot["head"] = (-pitch * 0.4, 0, 0)
            rot["tail.1"] = (0.25 + 0.3 * hgt, 0, 0)
            rot["tail.2"] = (0.3 + 0.3 * hgt, 0, 0)
            rot["tail.3"] = (0.35 + 0.25 * hgt, 0, 0)
            # Parabolic arc peaking mid-flight, plus small crouch/land dips.
            u_arc = min(max((t - 0.22) / 0.56, 0.0), 1.0)
            arc = 4 * u_arc * (1 - u_arc) if 0.0 < u_arc < 1.0 else 0.0
            root_loc = (0.0, 0.0, size * (0.55 * arc) + size * 0.07 * hgt)
        if wings != "none":
            # Wing bones point outward along +/−X with pref_z=world +Z, so local
            # X ~ world +Z: rotate around local X (flap up/down), mirrored per side.
            if clip == "idle":
                flap_amp, flap_freq = 0.16, 1.0
            elif clip == "walk":
                flap_amp, flap_freq = 0.10, 2.0
            elif clip in ("run", "jump"):
                flap_amp, flap_freq = 0.30, 2.0
            else:  # sit: wings folded gently against the back
                flap_amp, flap_freq = 0.05, 1.0
            flap = flap_amp * math.sin(2 * math.pi * flap_freq * t * cycles + 0.6)
            fold = -0.55 if clip == "sit" else 0.0
            for side_name, s in (("R", 1), ("L", -1)):
                rot[f"wing.{side_name}"] = (s * flap + fold, 0.0, 0.0)
        for bone_name, eul in rot.items():
            key_pose(arm, bone_name, frame, rot=eul)
        key_pose(arm, "hips", frame, loc=root_loc)
    if (total_frames - 1) % 2:
        pass  # last frame may be skipped; exporter samples by frame range
    if p.get("root_motion") and clip in ("walk", "run"):
        per_cycle = 0.8 if clip == "walk" else 1.5  # gait-cycle travel, in units of body size
        keyframe_armature_travel(arm, total_frames, size * per_cycle * cycles)
    bpy.context.scene.frame_set(1)
    return arm
