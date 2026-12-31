"""Procedural robot generator.  Reuses the humanoid skeleton/animation core
(``humanoid.animate_humanoid``) with a mechanical body: joint spheres,
panelled torso, emissive visor/core, antenna and selectable arm tools."""

from __future__ import annotations

import math

from mathutils import Vector

import common
from common import (
    assign_weights,
    bone_provider,
    box,
    build_armature,
    cone_at,
    ellipsoid,
    ellipse_ring,
    limb,
    loft,
    make_material,
    set_seed,
    strip_subdiv,
    skin,
    torus,
    tube_along_points,
)
from humanoid import FRONT, animate_humanoid


def _v(x, y, z):
    return Vector((float(x), float(y), float(z)))


def build(recipe, cfg):
    p = recipe["params"]
    seed = recipe["seed"]
    set_seed(seed)
    H = p["height"]
    bulk = p["bulk"]
    tex_size = cfg["texture"]
    radial = cfg["radial"]
    subdiv = max(cfg["subdiv"] - 1, 0)  # robots read better with crisper panels
    bevel_seg = cfg["bevel"]
    digitigrade = p["leg_style"] == "digitigrade"

    hip_z = H * 0.50 if not digitigrade else H * 0.54
    ankle_z = H * 0.055
    shoulder_z = H * 0.80
    neck_base_z = H * 0.815
    head_r = H * 0.085
    head_cz = H - head_r * 0.95
    shoulder_x = H * (0.13 + bulk * 0.03)
    hip_x = H * 0.062

    def B(name, parent, head, tail):
        return {"name": name, "parent": parent, "head": head, "tail": tail, "pref_z": FRONT}

    bones = [
        B("hips", None, _v(0, 0, hip_z - 0.015 * H), _v(0, 0, hip_z + 0.09 * H)),
        B("spine", "hips", _v(0, 0, hip_z + 0.09 * H), _v(0, 0, H * 0.66)),
        B("chest", "spine", _v(0, 0, H * 0.66), _v(0, 0, neck_base_z)),
        B("neck", "chest", _v(0, 0, neck_base_z), _v(0, 0, head_cz - head_r * 0.35)),
        B("head", "neck", _v(0, 0, head_cz - head_r * 0.55), _v(0, 0, head_cz + head_r * 0.8)),
    ]
    J = {}
    for side, s in (("R", 1), ("L", -1)):
        shoulder_joint = _v(s * shoulder_x, 0, shoulder_z)
        elbow = shoulder_joint + _v(s * 0.18, -0.05, -1.0).normalized() * (H * 0.165)
        wrist = elbow + _v(s * 0.08, -0.12, -1.0).normalized() * (H * 0.145)
        fingertips = wrist + _v(s * 0.03, -0.10, -1.0).normalized() * (H * 0.095)
        hip_joint = _v(s * hip_x, 0, hip_z)
        if digitigrade:
            knee = _v(s * hip_x, H * 0.03, hip_z - H * 0.20)
            ankle = _v(s * hip_x * 0.9, H * 0.055, ankle_z + H * 0.10)
        else:
            knee = _v(s * hip_x * 0.92, -H * 0.004, hip_z - (hip_z - ankle_z) * 0.52)
            ankle = _v(s * hip_x * 0.85, 0, ankle_z)
        toe = ankle + _v(0, -H * 0.11, -H * 0.03)
        bones += [
            B(f"shoulder.{side}", "chest", _v(s * 0.03 * H, 0, shoulder_z), shoulder_joint),
            B(f"upper_arm.{side}", f"shoulder.{side}", shoulder_joint, elbow),
            B(f"forearm.{side}", f"upper_arm.{side}", elbow, wrist),
            B(f"hand.{side}", f"forearm.{side}", wrist, fingertips),
            B(f"thigh.{side}", "hips", hip_joint, knee),
            B(f"shin.{side}", f"thigh.{side}", knee, ankle),
            B(f"foot.{side}", f"shin.{side}", ankle, toe),
        ]
        J[f"shoulder.{side}"] = shoulder_joint
        J[f"elbow.{side}"] = elbow
        J[f"wrist.{side}"] = wrist
        J[f"fingertips.{side}"] = fingertips
        J[f"hip.{side}"] = hip_joint
        J[f"knee.{side}"] = knee
        J[f"ankle.{side}"] = ankle
        J[f"toe.{side}"] = toe

    arm = build_armature("RobotRig", bones)
    by_name = {b["name"]: b for b in bones}

    def prov(names, scale=1.25):
        out = []
        for n in names:
            bd = by_name[n]
            r = H * 0.075 * scale
            if n.startswith("hand"):
                r = H * 0.05 * scale
            if n == "head":
                r = head_r * 1.3 * scale
            out.append(bone_provider(n, bd["head"], bd["tail"], r))
        return out

    def sk(obj, names, sub=None):
        assign_weights(obj, prov(names))
        skin(obj, arm, subdiv if sub is None else sub)
        return obj

    primary = make_material("RobotBody", p["primary_color"], roughness=0.38, metallic=0.85,
                            texture_kind="metal", texture_size=tex_size, seed=seed + 3)
    dark = make_material("RobotDark", "#2c3138", roughness=0.5, metallic=0.7,
                         texture_kind="metal", texture_size=max(tex_size // 2, 256), seed=seed + 5)
    accent = make_material("RobotAccent", p["accent_color"], roughness=0.45, metallic=0.35)
    glow = make_material("Glow", p["glow_color"], roughness=0.25, emission=p["glow_color"],
                         emission_strength=3.0)

    torso_rx = H * (0.115 + bulk * 0.035)
    torso_ry = torso_rx * 0.68
    # Chest block: lofted, slightly tapered
    rings = []
    profile = [(hip_z - 0.04 * H, 0.82), (hip_z + 0.08 * H, 0.92), (H * 0.68, 1.05),
               (shoulder_z, 1.0), (neck_base_z + 0.02 * H, 0.62)]
    for z, sc in profile:
        rings.append(ellipse_ring(_v(0, 0, z), torso_rx * sc, torso_ry * sc, radial))
    torso = loft("Torso", rings, primary)
    sk(torso, ["hips", "spine", "chest", "neck"], sub=max(subdiv, 1))
    # Chest plate + core light
    plate = box("ChestPlate", _v(0, -torso_ry * 0.92, H * 0.70),
                (torso_rx * 1.05, H * 0.026, H * 0.17), accent,
                bevel=H * 0.010, bevel_segments=bevel_seg)
    sk(plate, ["chest", "spine"], sub=0)
    core = limb("CoreLight", _v(0, -torso_ry * 1.06, H * 0.72), _v(0, -torso_ry * 1.22, H * 0.72),
                H * 0.032, H * 0.032, glow, seg=20)
    sk(core, ["chest"], sub=0)
    # Pelvis block
    pelvis = box("Pelvis", _v(0, 0, hip_z - 0.01 * H),
                 (torso_rx * 1.45, torso_ry * 1.5, H * 0.11), dark,
                 bevel=H * 0.016, bevel_segments=bevel_seg)
    sk(pelvis, ["hips", "spine"], sub=0)
    # Backpack: none / box / twin tanks
    backpack_style = p.get("backpack", "box")
    if backpack_style == "box":
        pack = box("Backpack", _v(0, torso_ry * 1.15, H * 0.70),
                   (torso_rx * 1.2, H * 0.06, H * 0.26), dark,
                   bevel=H * 0.012, bevel_segments=bevel_seg)
        sk(pack, ["chest", "spine"], sub=0)
    elif backpack_style == "tanks":
        for sx in (-1, 1):
            tank = limb(f"Tank.{sx}", _v(sx * torso_rx * 0.45, torso_ry * 1.22, H * 0.56),
                        _v(sx * torso_rx * 0.45, torso_ry * 1.22, H * 0.84),
                        H * 0.046, H * 0.046, primary, seg=max(radial // 2 + 4, 12))
            sk(tank, ["chest", "spine"], sub=0)
            cap = ellipsoid(f"TankCap.{sx}", _v(sx * torso_rx * 0.45, torso_ry * 1.22, H * 0.845),
                            (H * 0.047, H * 0.047, H * 0.02), accent, seg=12, rings=8)
            sk(cap, ["chest", "spine"], sub=0)

    # Head
    if p["head_style"] == "box":
        head = box("Head", _v(0, 0, head_cz), (head_r * 1.85, head_r * 1.7, head_r * 1.75),
                   primary, bevel=head_r * 0.18, bevel_segments=bevel_seg)
        sk(head, ["head", "neck"], sub=0)
        face_y = -head_r * 0.80
    else:
        head = ellipsoid("Head", _v(0, 0, head_cz),
                         (head_r * 0.95, head_r * 0.92, head_r * 1.02), primary,
                         seg=max(radial, 18), rings=max(int(radial * 0.75), 12))
        sk(head, ["head", "neck"])
        face_y = -head_r * 0.80
    visor = box("Visor", _v(0, face_y - H * 0.004, head_cz + head_r * 0.10),
                (head_r * 1.12, H * 0.022, head_r * 0.36), glow,
                bevel=H * 0.006, bevel_segments=2)
    sk(visor, ["head"], sub=0)
    mouth_grille = box("MouthGrille", _v(0, face_y + head_r * 0.06, head_cz - head_r * 0.38),
                       (head_r * 0.66, H * 0.016, head_r * 0.20), dark, bevel=0.003)
    sk(mouth_grille, ["head"], sub=0)
    # Ear discs
    for side, s in (("R", 1), ("L", -1)):
        disc = limb(f"EarDisc.{side}", _v(s * head_r * 0.88, 0, head_cz), _v(s * head_r * 1.06, 0, head_cz),
                    head_r * 0.30, head_r * 0.30, accent, seg=16)
        sk(disc, ["head"], sub=0)
    # Antenna
    if p["antenna"] > 0.03:
        ah = H * (0.03 + p["antenna"] * 0.10)
        top = _v(head_r * 0.35, 0, head_cz + head_r * 1.0)
        ant = limb("Antenna", top, top + _v(H * 0.015, 0, ah), H * 0.007, H * 0.005, dark, seg=10)
        sk(ant, ["head"], sub=0)
        tip = ellipsoid("AntennaTip", top + _v(H * 0.015, 0, ah + H * 0.012), (H * 0.016,) * 3, glow, seg=14, rings=10)
        sk(tip, ["head"], sub=0)
        strip_subdiv(tip)

    upper_r = H * (0.038 + bulk * 0.014)
    fore_r = upper_r * 0.82
    for side, s in (("R", 1), ("L", -1)):
        shoulder = J[f"shoulder.{side}"]
        elbow = J[f"elbow.{side}"]
        wrist = J[f"wrist.{side}"]
        fingertips = J[f"fingertips.{side}"]
        # Shoulder joint sphere
        sj = ellipsoid(f"ShoulderJoint.{side}", shoulder, (upper_r * 1.35,) * 3, accent,
                       seg=18, rings=12)
        sk(sj, [f"shoulder.{side}", f"upper_arm.{side}", "chest"])
        ua = limb(f"UpperArm.{side}", shoulder, elbow, upper_r, upper_r * 0.78, primary, seg=radial)
        sk(ua, [f"upper_arm.{side}"])
        ej = ellipsoid(f"ElbowJoint.{side}", elbow, (upper_r * 0.80,) * 3, dark, seg=16, rings=12)
        sk(ej, [f"upper_arm.{side}", f"forearm.{side}"])
        fa = limb(f"Forearm.{side}", elbow, wrist, fore_r * 0.95, fore_r * 0.60, primary, seg=radial)
        sk(fa, [f"forearm.{side}"])
        # Hand / tool
        if p["arm_tool"] == "claws":
            palm = ellipsoid(f"Palm.{side}", wrist.lerp(fingertips, 0.35),
                             (H * 0.030, H * 0.026, H * 0.032), dark, seg=14, rings=10)
            sk(palm, [f"hand.{side}"])
            for ci in range(3):
                off = (ci - 1) * H * 0.018
                base = wrist.lerp(fingertips, 0.75) + _v(off, -H * 0.006, 0)
                tip = base + _v(off * 0.6, -H * 0.012, -H * 0.055)
                claw = cone_at(f"Claw.{side}.{ci}", base, tip - base, (tip - base).length, H * 0.009, primary, seg=10)
                sk(claw, [f"hand.{side}"], sub=0)
        elif p["arm_tool"] == "blaster" and side == "R":
            grip = box("BlasterGrip", wrist.lerp(fingertips, 0.30),
                       (H * 0.030, H * 0.028, H * 0.070), dark, bevel=0.004)
            sk(grip, [f"hand.{side}"], sub=0)
            muzzle = fingertips + _v(0, -H * 0.010, -H * 0.010)
            barrel = limb("BlasterBarrel", wrist.lerp(fingertips, 0.45), muzzle, H * 0.013, H * 0.011, primary, seg=12)
            sk(barrel, [f"hand.{side}"], sub=0)
            cell = ellipsoid("BlasterCell", wrist.lerp(fingertips, 0.60) + _v(0, -H * 0.014, 0),
                             (H * 0.010,) * 3, glow, seg=10, rings=8)
            sk(cell, [f"hand.{side}"], sub=0)
            strip_subdiv(cell)
            # Left hand stays a simple mitt
            mitt = ellipsoid(f"Hand.{side}", wrist.lerp(fingertips, 0.45),
                             (H * 0.028, H * 0.022, H * 0.042), dark, seg=14, rings=10)
            sk(mitt, [f"hand.{side}"])
        else:
            mitt = ellipsoid(f"Hand.{side}", wrist.lerp(fingertips, 0.45),
                             (H * 0.028, H * 0.022, H * 0.042), dark, seg=14, rings=10)
            sk(mitt, [f"hand.{side}"])
            # Three finger segments on high detail
            if cfg["detail"] >= 0.5:
                knuckle = wrist.lerp(fingertips, 0.85)
                for fi in range(3):
                    off = (fi - 1) * H * 0.015
                    fbase = knuckle + _v(off, 0, 0)
                    ftip = fbase + _v(off * 0.3, -H * 0.004, -H * 0.030)
                    finger = limb(f"Finger.{side}.{fi}", fbase, ftip, H * 0.007, H * 0.0055, dark, seg=8)
                    sk(finger, [f"hand.{side}"], sub=0)

        # Legs
        hip_j = J[f"hip.{side}"]
        knee = J[f"knee.{side}"]
        ankle = J[f"ankle.{side}"]
        thigh_r = H * (0.052 + bulk * 0.016)
        th = limb(f"Thigh.{side}", hip_j, knee, thigh_r, thigh_r * 0.62, primary, seg=radial)
        sk(th, [f"thigh.{side}"])
        kj = ellipsoid(f"KneeJoint.{side}", knee, (thigh_r * 0.60,) * 3, accent, seg=16, rings=12)
        sk(kj, [f"thigh.{side}", f"shin.{side}"])
        sh = limb(f"Shin.{side}", knee, ankle, thigh_r * 0.58, H * 0.032, primary, seg=radial)
        sk(sh, [f"shin.{side}"])
        foot = box(f"Foot.{side}", ankle + _v(0, -H * 0.045, -H * 0.020),
                   (H * 0.065, H * (0.16 if digitigrade else 0.14), H * 0.040), dark,
                   bevel=H * 0.010, bevel_segments=bevel_seg)
        sk(foot, [f"foot.{side}"], sub=max(subdiv - 1, 0))

    animate_humanoid(arm, recipe["animation"]["clip"], p, recipe["animation"]["fps"])
    return arm
