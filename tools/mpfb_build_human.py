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


def _clip_pose(clip, t):
    """Pose for a clip at time t (seconds).

    Returns (rotations, locations): bone -> (yaw, pitch, roll) small
    armature-space axis rotations in radians (yaw around +Z, pitch around
    +X, roll around +Y), and bone -> pose-bone local location offset.
    Bone names are those of MPFB's "game_engine" rig. The character faces
    -Y, so a forward segment swing corresponds to a NEGATIVE pitch; the
    walk spec below is written in absolute forward-swing angles and
    converted to parent-relative pitch deltas (calf relative to thigh,
    forearm relative to upper arm, ...), which is what pose bones key.
    """
    import math
    rot = {}
    loc = {}
    if clip == "idle":
        w = math.pi * t  # 2 s period

        def s(phase=0.0):
            return math.sin(w + phase)

        rot = {
            "spine_03": (0.0, 0.012 * s(), 0.0),        # chest breathing
            "spine_02": (0.0, 0.008 * s(), 0.0),
            "clavicle_l": (0.0, 0.006 * s(), 0.0),
            "clavicle_r": (0.0, 0.006 * s(), 0.0),
            "neck_01": (0.015 * s(0.7), 0.0, 0.0),
            "head": (0.035 * s(0.7), 0.010 * s(1.3), 0.0),
            "upperarm_l": (0.0, 0.015 * s(0.3), 0.0),
            "upperarm_r": (0.0, 0.015 * s(0.3), 0.0),
            "lowerarm_l": (0.0, 0.010 * s(0.8), 0.0),
            "lowerarm_r": (0.0, 0.010 * s(0.8), 0.0),
            "pelvis": (0.006 * s(), 0.0, 0.0),
        }
    elif clip == "run":
        p = 2.0 * math.pi * t / 0.7  # 0.7 s cycle, two steps + flight phases

        def fwd(bone, angle):
            rot[bone] = (0.0, -angle, 0.0)  # forward swing = -pitch around +X

        for side, ph in (("l", p), ("r", p + math.pi)):
            thigh = 0.85 * math.sin(ph)
            swing = max(0.0, math.sin(ph + 1.1))             # swing-through window
            bend = 0.25 + 1.30 * swing ** 2.2                # heel kick, backward+
            calf_abs = thigh - bend
            foot_abs = -0.15 + 0.35 * math.sin(ph + 2.8)     # toe-off / strike flick
            fwd(f"thigh_{side}", thigh)
            fwd(f"calf_{side}", calf_abs - thigh)
            fwd(f"foot_{side}", foot_abs - calf_abs)
            arm = -0.65 * math.sin(ph)                       # counter-swing, bigger
            elbow = 1.05 + 0.25 * math.sin(ph + 0.4)         # runner's L arms
            fwd(f"upperarm_{side}", arm)
            fwd(f"lowerarm_{side}", elbow)
            fwd(f"clavicle_{side}", 0.05 * math.sin(ph + math.pi))
        rot["pelvis"] = (0.10 * math.sin(p), 0.05, 0.06 * math.sin(p))
        # flight: pelvis rises twice per cycle, dips at mid-stance
        loc["pelvis"] = (0.0, 0.05 * (0.5 + 0.5 * math.sin(2 * p + 1.2)) - 0.015, 0.0)
        rot["spine_02"] = (0.0, 0.22 + 0.03 * math.sin(2 * p), 0.0)  # forward lean
        rot["spine_03"] = (0.0, 0.05 + 0.02 * math.sin(2 * p + 0.5), 0.0)
        rot["neck_01"] = (-0.04 * math.sin(p), -0.10, 0.0)   # gaze forward vs lean
        rot["head"] = (-0.05 * math.sin(p), -0.08, 0.0)
    elif clip == "jump":
        # 0.9 s in-place jump: stand -> crouch -> launch -> airborne tuck ->
        # land/absorb -> stand. Phase bumps keep frame 1 == last frame.
        def _ss(x):
            x = max(0.0, min(1.0, x))
            return x * x * (3.0 - 2.0 * x)

        def bump(tt, a, b, c, d):
            if tt < a:
                return 0.0
            if tt < b:
                return _ss((tt - a) / (b - a))
            if tt < c:
                return 1.0
            if tt < d:
                return 1.0 - _ss((tt - c) / (d - c))
            return 0.0

        crouch = bump(t, 0.02, 0.20, 0.30, 0.46)
        launch = bump(t, 0.28, 0.37, 0.41, 0.50)
        air = bump(t, 0.34, 0.46, 0.58, 0.70)
        land = bump(t, 0.64, 0.74, 0.84, 0.90)

        def fwd(bone, angle):
            rot[bone] = (0.0, -angle, 0.0)  # forward swing = -pitch around +X

        for side, dt in (("l", 0.0), ("r", 0.03)):
            tt = max(0.0, t - dt)
            cr = bump(tt, 0.02, 0.20, 0.30, 0.46)
            la = bump(tt, 0.28, 0.37, 0.41, 0.50)
            ai = bump(tt, 0.34, 0.46, 0.58, 0.70)
            ld = bump(tt, 0.64, 0.74, 0.84, 0.90)
            thigh = 0.88 * cr - 0.35 * la + 0.55 * ai - 0.45 * ld
            bend = 1.28 * cr + 0.10 * la + 0.95 * ai + 1.15 * ld
            calf_abs = thigh - bend
            foot_abs = 0.10 * cr - 0.95 * la - 0.35 * ai + 0.15 * ld
            fwd(f"thigh_{side}", thigh)
            fwd(f"calf_{side}", calf_abs - thigh)
            fwd(f"foot_{side}", foot_abs - calf_abs)
            arm = -0.50 * cr + 1.20 * la + 2.70 * ai + 0.50 * ld
            elbow = 0.60 * cr + 0.15 * la + 0.25 * ai + 0.50 * ld
            fwd(f"upperarm_{side}", arm)
            fwd(f"lowerarm_{side}", elbow)
            fwd(f"clavicle_{side}", 0.10 * ai - 0.05 * cr)
        pelvis_drop = -0.30 * crouch + 0.06 * launch + 0.30 * air - 0.20 * land
        loc["pelvis"] = (0.0, pelvis_drop, 0.0)
        rot["pelvis"] = (0.0, 0.12 * crouch - 0.04 * launch + 0.10 * air + 0.10 * land, 0.0)
        spine = 0.35 * crouch - 0.08 * launch + 0.10 * air + 0.30 * land
        rot["spine_02"] = (0.0, spine, 0.0)
        rot["spine_03"] = (0.0, 0.4 * spine, 0.0)
        rot["neck_01"] = (0.0, -0.35 * spine, 0.0)
        rot["head"] = (0.0, -0.30 * spine, 0.0)
    elif clip == "wave":
        # 2 s loop: right arm raises sideways (roll around +Y), forearm
        # continues up, hand oscillates. Left arm hangs relaxed.
        w = 2.0 * math.pi * t / 2.0

        def _ss(x):
            x = max(0.0, min(1.0, x))
            return x * x * (3.0 - 2.0 * x)

        def bump(tt, a, b, c, d):
            if tt < a:
                return 0.0
            if tt < b:
                return _ss((tt - a) / (b - a))
            if tt < c:
                return 1.0
            if tt < d:
                return 1.0 - _ss((tt - c) / (d - c))
            return 0.0

        raise_amt = bump(t, 0.15, 0.45, 1.55, 1.85)
        rot["upperarm_r"] = (0.0, -0.10 * raise_amt, 2.35 * raise_amt)
        rot["lowerarm_r"] = (0.0, -0.15 * raise_amt, 0.55 * raise_amt)
        rot["hand_r"] = (0.38 * raise_amt * math.sin(3.0 * w), 0.0, 0.20 * raise_amt)
        rot["upperarm_l"] = (0.0, 0.015 * math.sin(w + 0.3), 0.06)
        rot["lowerarm_l"] = (0.0, -0.18, 0.0)
        rot["spine_03"] = (0.0, 0.012 * math.sin(w), -0.05 * raise_amt)
        rot["neck_01"] = (0.10 * raise_amt, 0.02, -0.06 * raise_amt)
        rot["head"] = (0.14 * raise_amt, 0.03, -0.09 * raise_amt)
        rot["pelvis"] = (0.02 * math.sin(w), 0.0, 0.02 * raise_amt)
    elif clip == "sit":
        # 2 s loop: seated on an invisible chair (thighs horizontal, calves
        # vertical, feet planted), forearms resting forward, breathing.
        w = math.pi * t  # 2 s period (breathing + slow head drift)

        def fwd(bone, angle):
            rot[bone] = (0.0, -angle, 0.0)

        for side in ("l", "r"):
            fwd(f"thigh_{side}", 1.45)
            fwd(f"calf_{side}", -1.35)          # relative: calf abs ~vertical
            fwd(f"foot_{side}", 0.10)
            fwd(f"upperarm_{side}", 0.28)
            fwd(f"lowerarm_{side}", 0.55)       # forearms angled down onto thighs
            fwd(f"clavicle_{side}", 0.04)
        loc["pelvis"] = (0.0, -0.45 + 0.004 * math.sin(w), 0.0)
        rot["pelvis"] = (0.0, 0.06, 0.0)
        rot["spine_02"] = (0.0, 0.08 + 0.008 * math.sin(w), 0.0)
        rot["spine_03"] = (0.0, 0.04 + 0.012 * math.sin(w), 0.0)
        rot["neck_01"] = (0.04 * math.sin(w * 0.5 + 0.7), -0.06, 0.0)
        rot["head"] = (0.05 * math.sin(w * 0.5 + 0.7), -0.04, 0.0)
    elif clip == "dance":
        # 2 s loop: bounce on the beat (pelvis bob 2x/cycle), hip sway,
        # alternating arm pumps, one overhead arm accent on beat two.
        w = math.pi * t  # 2 s period base

        def _ss(x):
            x = max(0.0, min(1.0, x))
            return x * x * (3.0 - 2.0 * x)

        def bump(tt, a, b, c, d):
            if tt < a:
                return 0.0
            if tt < b:
                return _ss((tt - a) / (b - a))
            if tt < c:
                return 1.0
            if tt < d:
                return 1.0 - _ss((tt - c) / (d - c))
            return 0.0

        accent = bump(t, 0.85, 1.15, 1.45, 1.75)  # right arm overhead accent
        for side, ph in (("l", 2 * w), ("r", 2 * w + math.pi)):
            rot[f"upperarm_{side}"] = (0.0, -(0.55 * math.sin(ph) + 0.35), 0.12 * math.sin(ph + 0.6))
            rot[f"lowerarm_{side}"] = (0.0, -(0.95 + 0.25 * math.sin(ph + 0.8)), 0.0)
            rot[f"thigh_{side}"] = (0.0, -(0.10 + 0.07 * math.sin(2 * w + 0.4)), 0.04 * math.sin(w))
            rot[f"calf_{side}"] = (0.0, 0.18 + 0.10 * math.sin(2 * w + 0.4), 0.0)
            rot[f"foot_{side}"] = (0.0, -(0.05 * math.sin(2 * w + 1.2)), 0.0)
        # overhead accent overrides the right arm pump while active
        if accent > 0.0:
            yaw0, pitch0, roll0 = rot["upperarm_r"]
            rot["upperarm_r"] = (yaw0, pitch0 * (1 - accent), roll0 * (1 - accent) + 2.30 * accent)
            rot["lowerarm_r"] = (0.0, -0.35, 0.30 * accent)
        rot["pelvis"] = (0.12 * math.sin(w), -0.04, 0.10 * math.sin(w))
        loc["pelvis"] = (0.025 * math.sin(w), -0.03 + 0.028 * math.sin(2 * w + 0.5), 0.0)
        rot["spine_02"] = (-0.10 * math.sin(w), 0.06 + 0.03 * math.sin(2 * w + 0.5), 0.0)
        rot["spine_03"] = (-0.06 * math.sin(w + 0.4), 0.02 * math.sin(2 * w + 0.9), 0.05 * math.sin(w))
        rot["neck_01"] = (0.05 * math.sin(w + 0.3), -0.04, 0.0)
        rot["head"] = (0.08 * math.sin(w + 0.3), 0.055 * math.sin(2 * w + 0.5) - 0.03, 0.06 * math.sin(w))
        rot["clavicle_l"] = (0.0, 0.04 * math.sin(2 * w + math.pi), 0.0)
        rot["clavicle_r"] = (0.0, 0.04 * math.sin(2 * w), 0.0)
    elif clip == "talk":
        # 2 s loop: conversational head nods/drift with a gesturing right
        # hand synced to the nods, calm left arm, idle breathing.
        # (The game_engine rig has no jaw bone, so speech is sold by head
        # and hand motion, not mouth movement.)
        w = math.pi * t  # 2 s period
        nod = math.sin(2 * w) + 0.5 * math.sin(4 * w + 1.0)
        rot["head"] = (0.08 * math.sin(w + 0.4), 0.030 * nod - 0.015, 0.02 * math.sin(w + 1.1))
        rot["neck_01"] = (0.04 * math.sin(w + 0.4), 0.015 * nod, 0.0)
        rot["spine_03"] = (0.0, 0.012 * math.sin(w), 0.0)      # breathing (as idle)
        rot["spine_02"] = (0.0, 0.008 * math.sin(w), 0.0)
        # NB: the game_engine rest pose is an A-pose (~40 deg abduction), so
        # the gesturing arm gets negative roll (adduction toward the body)
        # to read as a waist-level conversational gesture, not a T-pose.
        rot["upperarm_r"] = (0.0, -(0.35 + 0.10 * math.sin(w + 0.2)), -0.45)
        rot["lowerarm_r"] = (0.0, -(0.50 + 0.18 * nod), 0.0)   # gesture pulses with nods
        rot["hand_r"] = (0.12 * nod, 0.0, 0.0)
        rot["upperarm_l"] = (0.0, 0.012 * math.sin(w + 0.3), 0.05)
        rot["lowerarm_l"] = (0.0, -0.15, 0.0)
        rot["pelvis"] = (0.006 * math.sin(w), 0.0, 0.0)
    elif clip == "walk":
        p = 2.0 * math.pi * t  # 1 s period, two steps

        def fwd(bone, angle):
            rot[bone] = (0.0, -angle, 0.0)  # forward swing = -pitch around +X

        for side, ph in (("l", p), ("r", p + math.pi)):
            thigh = 0.55 * math.sin(ph)                      # absolute, forward+
            swing = max(0.0, math.sin(ph + 0.9))             # swing-through window
            bend = 0.12 + 0.55 * swing ** 1.5                # knee flexion, backward+
            calf_abs = thigh - bend
            foot_abs = -0.08 + 0.10 * math.sin(ph + 2.0)     # near-flat, toe wiggle
            fwd(f"thigh_{side}", thigh)
            fwd(f"calf_{side}", calf_abs - thigh)            # relative to thigh
            fwd(f"foot_{side}", foot_abs - calf_abs)         # relative to calf
            arm = -0.38 * math.sin(ph)                       # counter-swing
            elbow = 0.22 + 0.08 * math.sin(ph + 0.5)         # forearm forward+
            fwd(f"upperarm_{side}", arm)
            fwd(f"lowerarm_{side}", elbow)                   # relative to upper arm
            fwd(f"clavicle_{side}", 0.03 * math.sin(ph + math.pi))
        rot["pelvis"] = (0.07 * math.sin(p), 0.02, 0.045 * math.sin(p))
        loc["pelvis"] = (0.0, 0.012 * (0.5 + 0.5 * math.sin(2 * p + 0.6)) - 0.002, 0.0)
        rot["spine_02"] = (0.0, 0.05 + 0.02 * math.sin(2 * p), 0.0)
        rot["spine_03"] = (0.0, 0.02 * math.sin(2 * p), 0.0)
        rot["neck_01"] = (-0.03 * math.sin(p), -0.04, 0.0)
        rot["head"] = (-0.04 * math.sin(p), -0.03, 0.0)
    return rot, loc


_CLIP_DURATIONS = {"idle": 2.0, "walk": 1.0, "run": 0.7, "jump": 0.9, "wave": 2.0,
                   "sit": 2.0, "dance": 2.0, "talk": 2.0}


# --- Morph (shape-key) animation tracks for clips ------------------------ #
# Microsoft viseme names (visemes01 pack).
_MS_VISEMES = ["aa_02", "aa_ah_ax_01", "ao_03", "aw_09", "ay_11", "d_t_n_19",
               "er_05", "ey_eh_uh_04", "f_v_18", "h_12", "k_g_ng_20", "l_14",
               "ow_08", "oy_10", "p_b_m_21", "r_13", "sh_ch_jh_zh_16", "sil_00",
               "s_z_15", "th_dh_17", "w_uw_07", "y_iy_ih_ix_06"]
# Meta viseme names (visemes02 pack).
_META_VISEMES = ["viseme_aa", "viseme_CH", "viseme_DD", "viseme_E", "viseme_FF",
                 "viseme_I", "viseme_kk", "viseme_nn", "viseme_O", "viseme_PP",
                 "viseme_RR", "viseme_sil", "viseme_SS", "viseme_TH", "viseme_U"]
# Pseudo-speech segments for the talk clip: (microsoft, meta, t0, t1).
# Raised-cosine bumps per segment; starts/ends on silence so the loop is clean.
_SPEECH_SEGMENTS = [
    ("sil_00", "viseme_sil", 0.00, 0.12),
    ("aa_ah_ax_01", "viseme_aa", 0.12, 0.38),
    ("ey_eh_uh_04", "viseme_E", 0.38, 0.58),
    ("p_b_m_21", "viseme_PP", 0.58, 0.76),
    ("aa_02", "viseme_O", 0.76, 0.98),
    ("ow_08", "viseme_U", 0.98, 1.20),
    ("d_t_n_19", "viseme_DD", 1.20, 1.38),
    ("er_05", "viseme_RR", 1.38, 1.60),
    ("aa_ah_ax_01", "viseme_aa", 1.60, 1.82),
    ("sil_00", "viseme_sil", 1.82, 2.00),
]
# Classic + ARKit smile keys animated by the wave clip's smile ramp.
_WAVE_SMILE_KEYS = ["mouth-corner-puller", "mouth-upward-retraction",
                    "eye-left-slit", "eye-right-slit",
                    "mouthSmileLeft", "mouthSmileRight",
                    "cheekSquintLeft", "cheekSquintRight"]


def _smoothstep(a, b, x):
    if x <= a:
        return 0.0
    if x >= b:
        return 1.0
    u = (x - a) / (b - a)
    return u * u * (3.0 - 2.0 * u)


def _morph_values(clip, t, present):
    """Shape-key values for procedural clip mouth/expression animation.

    `present` is the set of shape-key names existing on the mesh. Returns
    {key_name: value} for present keys only. Talk: pseudo-speech viseme
    sequence (Microsoft set preferred, then Meta, then ARKit jaw/mouth
    units as fallback). Wave: smile-ramp envelope (multiplier of each
    key's static preset value, applied by the caller).
    """
    import math
    if clip == "talk":
        for idx in (0, 1):  # 0=microsoft names, 1=meta names
            if any(seg[idx] in present for seg in _SPEECH_SEGMENTS):
                vals = {}
                for seg in _SPEECH_SEGMENTS:
                    name = seg[idx]
                    if name not in present:
                        continue
                    u = (t - seg[2]) / max(1e-6, seg[3] - seg[2])
                    if 0.0 < u < 1.0:
                        w = math.sin(math.pi * u) ** 1.5
                        if w > vals.get(name, 0.0):
                            vals[name] = w
                return vals
        vals = {}
        voiced = 0.0
        close = 0.0
        for seg in _SPEECH_SEGMENTS:
            u = (t - seg[2]) / max(1e-6, seg[3] - seg[2])
            if 0.0 < u < 1.0:
                w = math.sin(math.pi * u) ** 1.5
                if seg[0] == "p_b_m_21":
                    close = max(close, w)
                elif seg[0] != "sil_00":
                    voiced = max(voiced, w)
        if "jawOpen" in present:
            vals["jawOpen"] = 0.55 * voiced
        if "mouthClose" in present:
            vals["mouthClose"] = 0.7 * close
        if "mouthFunnel" in present:
            vals["mouthFunnel"] = 0.3 * voiced
        return vals
    if clip == "wave":
        env = _smoothstep(0.3, 0.9, t) * (1.0 - _smoothstep(1.4, 1.9, t))
        return {name: env for name in _WAVE_SMILE_KEYS if name in present}
    return {}


def _merge_glb_morph_animation(glb_path, keep_name):
    """Merge separate morph-weight animations into the named clip animation.

    Blender's exporter emits shape-key animation as its own glTF
    animation (named after the mesh data), separate from the armature
    clip. Viewers keyed on the clip name would miss the morphs, so fold
    every other animation's channels/samplers into the clip animation
    (sampler indices remapped; binary chunk untouched).
    """
    import json as _json
    import struct as _struct
    with open(glb_path, "rb") as fh:
        data = fh.read()
    if data[:4] != b"glTF":
        return
    json_len = _struct.unpack("<I", data[12:16])[0]
    gltf = _json.loads(data[20:20 + json_len])
    anims = gltf.get("animations") or []
    if len(anims) < 2:
        return
    keep_idx = next((i for i, a in enumerate(anims) if a.get("name") == keep_name), 0)
    keep = anims[keep_idx]
    merged_channels = list(keep.get("channels", []))
    merged_samplers = list(keep.get("samplers", []))
    for i, anim in enumerate(anims):
        if i == keep_idx:
            continue
        offset = len(merged_samplers)
        merged_samplers.extend(anim.get("samplers", []))
        for chan in anim.get("channels", []):
            merged_channels.append({"sampler": chan["sampler"] + offset,
                                    "target": chan["target"]})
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
    print(f"MPFB: merged morph animation into {keep_name!r} ({len(merged_channels)} channels)")


def _bake_clip(armature_obj, clip="idle", fps=30, root_motion=False, mesh_obj=None):
    """Key a looping clip ("idle"/"walk") on the given armature.

    Rotations are composed as small armature-space axis deltas onto each
    bone's rest orientation (R_local = R_rest^-1 . D . R_rest), so the
    result does not depend on guessing bone-local axes. All motion is
    periodic with the clip duration, so frame 1 equals the last frame
    (clean loop). Returns the action name.
    """
    import math
    import bpy
    from mathutils import Quaternion

    duration = _CLIP_DURATIONS[clip]
    last_frame = int(duration * fps) + 1
    pose_bones = armature_obj.pose.bones

    sample_rot, sample_loc = _clip_pose(clip, 0.0)
    targets = {}
    for name in set(sample_rot) | set(sample_loc):
        pb = pose_bones.get(name)
        if pb is None:
            continue
        if name in sample_rot:
            pb.rotation_mode = "QUATERNION"
        rest_inv = pb.bone.matrix_local.to_quaternion().inverted()
        targets[name] = (pb, rest_inv)
    if not targets:
        raise RuntimeError("no known game_engine bones found on armature")

    bpy.context.scene.render.fps = fps
    if clip in ("idle", "sit", "talk"):
        step = max(1, fps // 6)
    elif clip == "wave":
        step = 3
    else:
        step = 2
    # Root-motion travel (walk/run only): key the Root bone location along
    # the armature-space forward axis (-Y), converted into the Root bone's
    # local frame via its rest rotation (no axis guessing).
    root_pb = pose_bones.get("Root")
    root_dir_local = None
    travel = 0.0
    if root_motion and clip in ("walk", "run") and root_pb is not None:
        from mathutils import Vector
        speed = 1.4 if clip == "walk" else 3.2  # m/s nominal gait speed
        travel = speed * duration
        root_dir_local = root_pb.bone.matrix_local.to_3x3().inverted() @ Vector((0.0, -1.0, 0.0))
    frames = list(range(1, last_frame + 1, step))
    if frames[-1] != last_frame:
        frames.append(last_frame)
    for frame in frames:
        t = (frame - 1) / float(fps)
        rot, loc = _clip_pose(clip, t)
        for name, (pb, rest_inv) in targets.items():
            if name in rot:
                yaw, pitch, roll = rot[name]
                dq = (Quaternion((0, 0, 1), yaw)
                      @ Quaternion((1, 0, 0), pitch)
                      @ Quaternion((0, 1, 0), roll))
                pb.rotation_quaternion = rest_inv @ dq @ rest_inv.inverted()
                pb.keyframe_insert("rotation_quaternion", frame=frame)
            if name in loc:
                pb.location = loc[name]
                pb.keyframe_insert("location", frame=frame)
        if root_dir_local is not None:
            root_pb.location = root_dir_local * (travel * (t / duration))
            root_pb.keyframe_insert("location", frame=frame)

    # Morph animation on the basemesh (talk visemes / wave smile ramp).
    # Keyframed on the mesh's Key datablock; the glTF exporter turns this
    # into a morph-weights animation channel. Wave values scale each
    # key's static (preset) value; talk values are absolute.
    if (mesh_obj is not None and mesh_obj.data is not None
            and mesh_obj.data.shape_keys and clip in ("talk", "wave")):
        _keys = mesh_obj.data.shape_keys.key_blocks
        _present = set(_keys.keys())
        _static = {kb.name: kb.value for kb in _keys}
        if clip == "talk":
            if any(n in _present for n in _MS_VISEMES):
                _candidates = [n for n in _MS_VISEMES if n in _present]
            elif any(n in _present for n in _META_VISEMES):
                _candidates = [n for n in _META_VISEMES if n in _present]
            else:
                _candidates = [n for n in ("jawOpen", "mouthClose", "mouthFunnel")
                               if n in _present]
        else:
            _candidates = [n for n in _WAVE_SMILE_KEYS if n in _present]
        for _name in _candidates:
            _kb = _keys[_name]
            for _f in range(1, last_frame + 1):
                _t = (_f - 1) / float(fps)
                _v = _morph_values(clip, _t, _present).get(_name, 0.0)
                _kb.value = (_static.get(_name, 0.0) * _v) if clip == "wave" else _v
                _kb.keyframe_insert("value", frame=_f)
            _v0 = _morph_values(clip, 0.0, _present).get(_name, 0.0)
            _kb.value = (_static.get(_name, 0.0) * _v0) if clip == "wave" else _v0
        if _candidates:
            print(f"MPFB: morph animation for clip {clip!r} on keys {sorted(_candidates)}")

    action = bpy.data.actions.get(clip)
    if action is None and armature_obj.animation_data:
        action = armature_obj.animation_data.action
    if action is not None:
        action.name = clip
        if armature_obj.animation_data:
            armature_obj.animation_data.action = action
    return clip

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

    # Optional facial expression (recipe param "expression"): load classic
    # MH expression-unit targets, bundled with MPFB under
    # targets/expression/units/<ethnicity>/, as shape keys at preset
    # weights. Like the macro details they export as morph targets with
    # the preset weights as mesh weights, so the expression shows by
    # default and game engines can re-pose it. Loaded BEFORE the height
    # bake below, in the same key space as the macro details:
    # Mesh.transform() scales mesh verts but NOT shape-key data, so any
    # target loaded after the bake would land in the wrong space.
    applied_expression = "neutral"
    faceunit_count = 0
    expression = str(params.get("expression", "neutral")).strip().lower()
    # Optional ARKit faceunits (recipe param arkit_faceunits): when the
    # faceunits01 pack is installed, its 52 morph channels replace the
    # classic units below (loaded here pre-bake like the classic units;
    # interpolated onto fitted children after fitting — see below).
    _arkit_raw = params.get("arkit_faceunits", False)
    arkit_wanted = (str(_arkit_raw).strip().lower() in ("1", "true", "yes")
                    if isinstance(_arkit_raw, str) else bool(_arkit_raw))
    use_arkit = False
    if arkit_wanted:
        try:
            _FaceService = dynamic_import("mpfb.services.faceservice", "FaceService")
            use_arkit = bool(_FaceService.is_faceunits01_installed(True))
        except Exception as exc:
            print(f"MPFB: faceunits01 probe unavailable ({exc})")
        if not use_arkit:
            print("MPFB: arkit_faceunits requested but faceunits01 pack not "
                  "installed; falling back to classic expression units")
    _EXPRESSIONS = {
        "smile": [("mouth-corner-puller", 1.0), ("mouth-upward-retraction", 0.5),
                  ("eye-left-slit", 0.3), ("eye-right-slit", 0.3)],
        "sad": [("mouth-depression", 0.85), ("eyebrows-left-inner-up", 0.7),
                ("eyebrows-right-inner-up", 0.7), ("mouth-compression", 0.3)],
        "angry": [("eyebrows-left-down", 1.0), ("eyebrows-right-down", 1.0),
                  ("nose-compression", 0.55), ("mouth-compression", 0.6),
                  ("eye-left-slit", 0.35), ("eye-right-slit", 0.35)],
        "surprised": [("eyebrows-left-up", 0.75), ("eyebrows-right-up", 0.75),
                      ("mouth-open", 0.55), ("eye-left-opened-up", 0.6),
                      ("eye-right-opened-up", 0.6)],
    }
    # ARKit equivalents (bare face-unit names = exported morph names).
    _ARKIT_PRESETS = {
        "smile": {"mouthSmileLeft": 0.9, "mouthSmileRight": 0.9,
                  "cheekSquintLeft": 0.3, "cheekSquintRight": 0.3,
                  "eyeSquintLeft": 0.2, "eyeSquintRight": 0.2},
        "sad": {"mouthFrownLeft": 0.8, "mouthFrownRight": 0.8,
                "browInnerUp": 0.65, "mouthShrugLower": 0.3},
        "angry": {"browDownLeft": 1.0, "browDownRight": 1.0,
                  "noseSneerLeft": 0.4, "noseSneerRight": 0.4,
                  "mouthPressLeft": 0.5, "mouthPressRight": 0.5,
                  "eyeSquintLeft": 0.4, "eyeSquintRight": 0.4},
        "surprised": {"browOuterUpLeft": 0.7, "browOuterUpRight": 0.7,
                      "browInnerUp": 0.4, "eyeWideLeft": 0.7,
                      "eyeWideRight": 0.7, "jawOpen": 0.45,
                      "mouthFunnel": 0.3},
    }
    if expression in _EXPRESSIONS and not use_arkit:
        try:
            targets_root = LocationService.get_mpfb_data("targets")
            skin_hex_tmp = str(params.get("skin_color", "#c68863"))
            try:
                _r, _g, _b = (int(skin_hex_tmp[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
                _lum = 0.2126 * _r + 0.7152 * _g + 0.0722 * _b
            except Exception:
                _lum = 0.55
            eth_bucket = "african" if _lum < 0.30 else ("asian" if _lum < 0.48 else "caucasian")
            loaded_units = []
            for stem, weight in _EXPRESSIONS[expression]:
                unit_path = None
                for eth in (eth_bucket, "caucasian"):
                    cand = os.path.join(targets_root, "expression", "units", eth,
                                        stem + ".target.gz")
                    if os.path.exists(cand):
                        unit_path = cand
                        break
                if unit_path:
                    TargetService.load_target(human, unit_path, weight=float(weight))
                    loaded_units.append(stem)
                else:
                    print(f"MPFB: expression unit {stem!r} not found, skipped")
            if loaded_units:
                applied_expression = expression
            print(f"MPFB: expression {expression!r} loaded "
                  f"({len(loaded_units)} units, ethnicity {eth_bucket})")
        except Exception as exc:
            print(f"MPFB: expression load skipped ({exc})")
    elif expression not in ("", "neutral", "none") and not use_arkit:
        print(f"MPFB: unknown expression {expression!r}; exporting neutral")
    if use_arkit:
        applied_expression = expression if expression in _EXPRESSIONS else "neutral"
        if applied_expression == "neutral" and expression not in ("", "neutral", "none"):
            print(f"MPFB: unknown expression {expression!r}; exporting neutral ARKit channels")
        try:
            FaceService = dynamic_import("mpfb.services.faceservice", "FaceService")
            FaceService.load_targets(human, load_microsoft_visemes=False,
                                     load_meta_visemes=False, load_arkit_faceunits=True)
            _preset = _ARKIT_PRESETS.get(applied_expression, {})
            _face_mod = sys.modules.get(FaceService.__module__)
            _arkit_units = getattr(_face_mod, "ARKIT_FACEUNITS", None) or list(_preset.keys())
            _keys = human.data.shape_keys
            if _keys:
                for _unit in _arkit_units:
                    _kb = _keys.key_blocks.get(_unit)
                    if _kb is not None:
                        faceunit_count += 1
                        if _unit in _preset:
                            _kb.value = float(_preset[_unit])
            print(f"MPFB: faceunits01 loaded ({faceunit_count} channels, "
                  f"expression {applied_expression!r})")
        except Exception as exc:
            print(f"MPFB: faceunits01 load skipped ({exc})")

    # Optional viseme morph channels (recipe param visemes =
    # "microsoft" | "meta" | "both"): loaded pre-bake like the other
    # morphs; the talk clip animates them (see _morph_values). Missing
    # packs simply yield zero channels (bulk_load skips unresolved
    # targets), so this never fails the build.
    viseme_count = 0
    visemes_mode = str(params.get("visemes", "")).strip().lower()
    if visemes_mode in ("microsoft", "meta", "both"):
        try:
            FaceService = dynamic_import("mpfb.services.faceservice", "FaceService")
            FaceService.load_targets(
                human,
                load_microsoft_visemes=visemes_mode in ("microsoft", "both"),
                load_meta_visemes=visemes_mode in ("meta", "both"),
                load_arkit_faceunits=False)
            _face_mod = sys.modules.get(FaceService.__module__)
            _vkeys = human.data.shape_keys
            if _vkeys:
                _want = []
                if visemes_mode in ("microsoft", "both"):
                    _want += list(getattr(_face_mod, "MICROSOFT_VISEMES", []) or [])
                if visemes_mode in ("meta", "both"):
                    _want += list(getattr(_face_mod, "META_VISEMES", []) or [])
                viseme_count = sum(1 for n in _want if n in _vkeys.key_blocks)
            print(f"MPFB: visemes loaded ({viseme_count} channels, mode {visemes_mode!r})")
            if not viseme_count:
                print("MPFB: viseme pack(s) not installed; continuing without visemes")
        except Exception as exc:
            print(f"MPFB: viseme load skipped ({exc})")

    # --- Exact height ----------------------------------------------------- #
    # Bake the uniform height correction into the basemesh vertices BEFORE
    # rigging and asset fitting. (Object-level scale on the human alone
    # leaves rig/clothes/hair behind: observed hair displaced ~20 cm.)
    from mathutils import Matrix, Vector
    height_scale = 1.0
    bpy.context.view_layer.update()
    corners = [human.matrix_world @ Vector(c) for c in human.bound_box]
    current_h = max(c.z for c in corners) - min(c.z for c in corners)
    if current_h > 1e-6 and abs(current_h - height_m) > 0.005:
        s = height_m / current_h
        height_scale = s
        human.data.transform(Matrix.Diagonal((s, s, s, 1.0)))
        bpy.context.view_layer.update()
        print(f"MPFB: scaled to recipe height {height_m:.2f} m (was {current_h:.2f} m)")

    # --- Skin ------------------------------------------------------------- #
    skin_hex = str(params.get("skin_color", "#c68863"))

    def _skin_candidates(hexcol):
        # Map the recipe's skin tone to the closest pack skin (.mhmat):
        # young_<african|asian|caucasian>_<female|male>. Gender is blended
        # (macro 0.5), so female variants are tried first.
        try:
            r, g, b = (int(hexcol[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
            lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        except Exception:
            lum = 0.55
        bucket = "african" if lum < 0.30 else ("asian" if lum < 0.48 else "caucasian")
        return [f"young_{bucket}_female.mhmat", f"young_{bucket}_male.mhmat",
                "young_caucasian_female.mhmat", "young_caucasian_male.mhmat",
                "default.mhmat"]

    skin_applied = False
    for skin_name in _skin_candidates(skin_hex):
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
                return True
            except Exception as exc:
                print(f"MPFB: {asset_type} {fname} failed ({exc})")
        print(f"MPFB: {asset_type} skipped (assets not found in {subdir}/)")
        return False

    try_asset(["low-poly.mhclo", "lowpoly.mhclo", "high-poly.mhclo"], "eyes", "Eyes")
    try_asset(["eyebrow001.mhclo"], "eyebrows", "Eyebrows")
    try_asset(["eyelashes01.mhclo"], "eyelashes", "Eyelashes")
    hair_style = str(params.get("hair_style", "short"))
    # Filenames verified against the official CC0 system-assets pack
    # (makehuman_system_assets_cc0.zip; see PIPELINE §10.18). The pack has
    # no bun01/mohawk01/curly01, so those styles fall back to the closest
    # available haircut.
    hair_map = {
        "short": ["short01.mhclo", "short02.mhclo"],
        "long": ["long01.mhclo"],
        "ponytail": ["ponytail01.mhclo"],
        "bob": ["bob01.mhclo", "bob02.mhclo"],
        "braid": ["braid01.mhclo"],
        "afro": ["afro01.mhclo"],
        "bun": ["ponytail01.mhclo"],
        "mohawk": ["short03.mhclo"],
        "curly": ["afro01.mhclo", "bob02.mhclo"],
        "bald": [],
    }
    try_asset(hair_map.get(hair_style, []), "hair", "Hair")
    # The CC0 pack ships gendered suits and shoes only (no robe, dress or
    # armor). fancy/armor/dress/rogue/mage/scifi therefore fall back to the
    # closest suit. Our human blends gender=0.5 over a female-based
    # basemesh, so female variants are tried first — unless the recipe has
    # a beard, in which case the male cut is tried first (better fit).
    def _gender_order(suffixes):
        beard = str(params.get("beard", "none")).strip().lower()
        prefixes = ("male_", "female_") if beard not in ("", "none", "0") else ("female_", "male_")
        return [pre + suf for suf in suffixes for pre in prefixes]

    outfit_suffixes = {
        "casual": ["casualsuit01.mhclo", "casualsuit02.mhclo"],
        "sport": ["sportsuit01.mhclo", "casualsuit02.mhclo"],
        "formal": ["elegantsuit01.mhclo"],
        "work": ["worksuit01.mhclo", "casualsuit02.mhclo"],
        "fantasy": ["elegantsuit01.mhclo"],
        "armor": ["elegantsuit01.mhclo"],
        "dress": ["elegantsuit01.mhclo"],
        "scifi": ["casualsuit03.mhclo", "casualsuit01.mhclo"],
        "rogue": ["elegantsuit01.mhclo"],
        "mage": ["elegantsuit01.mhclo"],
    }
    outfit_key = str(params.get("outfit", "casual"))
    clothes_ok = try_asset(_gender_order(outfit_suffixes.get(outfit_key, [])), "clothes", "Clothes")
    # Pack suits end at the ankles (bare feet in renders); add pack shoes
    # for the pants outfits. (Formal/fantasy/etc. keep their own footwear
    # look — sneakers with a blazer would clash.)
    if clothes_ok and outfit_key in ("casual", "sport", "work", "scifi"):
        try_asset(["shoes01.mhclo", "shoes02.mhclo"], "clothes", "Clothes")

    # --- ARKit interpolation onto fitted children (optional) -------------- #
    # FaceService.interpolate_targets() offsets from mesh verts, but our
    # height bake scaled verts without scaling shape-key data, so its
    # offsets would mix spaces (measured garbage). Interpolate manually
    # in key space: offset = (key - BasisKey) * height_scale, applied to
    # the fitted child verts (which live in scaled space).
    if (arkit_wanted and use_arkit and faceunit_count) or viseme_count:
        try:
            FaceService = dynamic_import("mpfb.services.faceservice", "FaceService")
            ClothesService = dynamic_import("mpfb.services.clothesservice", "ClothesService")
            ObjectService = dynamic_import("mpfb.services.objectservice", "ObjectService")
            Mhclo = dynamic_import("mpfb.entities.clothes.mhclo", "Mhclo")
            _face_mod = sys.modules.get(FaceService.__module__)
            _arkit_units = set(getattr(_face_mod, "ARKIT_FACEUNITS", []) or [])
            _arkit_units.update(getattr(_face_mod, "MICROSOFT_VISEMES", []) or [])
            _arkit_units.update(getattr(_face_mod, "META_VISEMES", []) or [])
            _basis_kb = human.data.shape_keys.key_blocks["Basis"]
            _src_keys = [kb for kb in human.data.shape_keys.key_blocks
                         if kb.name in _arkit_units]
            _root = human.parent or human
            _interp_children = 0
            for _child in ObjectService.get_list_of_children(_root):
                if _child == human or _child.type != "MESH":
                    continue
                _mhclo_path = ClothesService.find_clothes_absolute_path(_child)
                if not _mhclo_path:
                    continue
                _mh = Mhclo()
                _mh.load(_mhclo_path)
                if not getattr(_mh, "verts", None):
                    continue
                if not _child.data.shape_keys:
                    _child.shape_key_add(name="Basis", from_mix=False)
                _child_keys = _child.data.shape_keys.key_blocks
                for _src in _src_keys:
                    if _src.name in _child_keys:
                        continue
                    _new_key = _child.shape_key_add(name=_src.name, from_mix=False)
                    _new_key.value = _src.value
                    _changed = False
                    for _ci, _mapping in _mh.verts.items():
                        if _ci >= len(_child.data.vertices):
                            break
                        _off = Vector((0.0, 0.0, 0.0))
                        for _v, _w in zip(_mapping["verts"], _mapping["weights"]):
                            if _v < len(_src.data):
                                _off += (_src.data[_v].co - _basis_kb.data[_v].co) * (_w * height_scale)
                        if _off.length > 0.0001:
                            _new_key.data[_ci].co = _child.data.vertices[_ci].co + _off
                            _changed = True
                    if _changed:
                        _interp_children += 1
                    else:
                        _child.shape_key_remove(_new_key)
            print(f"MPFB: morphs interpolated to {_interp_children} child keys")
        except Exception as exc:
            print(f"MPFB: faceunits interpolation skipped ({exc})")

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

    # Guarantee every exported mesh has a material on every slot: strict
    # glTF validation requires a material per primitive, and MPFB's export
    # copy can drop a slot (observed for the eyes mesh). Fill gaps with one
    # shared neutral fallback instead of failing validation.
    fallback_mat = None
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        slots = obj.data.materials
        needs = len(slots) == 0 or any(m is None for m in slots)
        if not needs:
            continue
        if fallback_mat is None:
            fallback_mat = bpy.data.materials.new("ModelForgeFallback")
            fallback_mat.use_nodes = True
            bsdf = fallback_mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (0.8, 0.8, 0.8, 1.0)
                bsdf.inputs["Roughness"].default_value = 0.6
        if len(slots) == 0:
            slots.append(fallback_mat)
        else:
            for i, m in enumerate(slots):
                if m is None:
                    slots[i] = fallback_mat
        print(f"MPFB: material fallback assigned to {obj.name}")

    # --- Texture size cap ------------------------------------------------- #
    # Pack textures are large PNGs; embedded verbatim they dominate the GLB
    # (~16 MB of images observed). Downscale Blender images above the cap
    # (recipe param texture_max, 0 disables) so exports stay light.
    try:
        tex_max = int(params.get("texture_max", 1024))
    except Exception:
        tex_max = 1024
    if tex_max > 0:
        for img in bpy.data.images:
            try:
                w, h = img.size
                m = max(w, h)
                if m > tex_max:
                    s = tex_max / float(m)
                    img.scale(max(1, int(w * s)), max(1, int(h * s)))
                    print(f"MPFB: texture {img.name} {w}x{h} -> {img.size[0]}x{img.size[1]}")
            except Exception as exc:
                print(f"MPFB: texture scale skipped for {img.name} ({exc})")

    # --- Idle clip -------------------------------------------------------- #
    # Bake a subtle looping idle onto the surviving export armature. (The
    # working rig was deleted by the cleanup above; only the export rig
    # remains in the scene.)
    baked_clip = None
    clip = "idle"
    anim_cfg = recipe.get("animation")
    if isinstance(anim_cfg, dict):
        clip = str(anim_cfg.get("clip", clip))
    elif isinstance(anim_cfg, str) and anim_cfg:
        clip = anim_cfg
    param_clip = params.get("animation")
    if isinstance(param_clip, str) and param_clip:
        clip = param_clip
    fps = 30
    if isinstance(anim_cfg, dict):
        try:
            fps = int(anim_cfg.get("fps", 30))
        except Exception:
            fps = 30
    def _truthy(v):
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes")
        return bool(v)

    root_motion = _truthy(recipe.get("root_motion")) or _truthy(params.get("root_motion"))
    export_armature = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    baked_duration = 0.0
    if export_armature is not None and clip in _CLIP_DURATIONS:
        try:
            baked_clip = _bake_clip(export_armature, clip=clip, fps=fps,
                                    root_motion=root_motion,
                                    mesh_obj=locals().get("export_basemesh"))
            baked_duration = _CLIP_DURATIONS[clip]
            print(f"MPFB: baked clip {baked_clip!r} on {export_armature.name}")
        except Exception as exc:
            print(f"MPFB: clip bake skipped ({exc})")
    elif clip not in _CLIP_DURATIONS:
        print(f"MPFB: clip {clip!r} not supported for MPFB rigs yet; exporting rest pose")

    blend_path = os.path.join(args.output_dir, f"{args.file_name}.blend")
    glb_path = os.path.join(args.output_dir, f"{args.file_name}.glb")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    bpy.ops.export_scene.gltf(filepath=glb_path, export_format="GLB",
                              export_apply=True, export_yup=True)
    if baked_clip:
        try:
            _merge_glb_morph_animation(glb_path, baked_clip)
        except Exception as exc:
            print(f"MPFB: animation merge skipped ({exc})")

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
    import re as _re
    slug = _re.sub(r"[^a-z0-9]+", "-", str(recipe.get("name", "Photoreal Human")).lower()).strip("-") or "photoreal-human"
    meta = {
        "generator": "character-mpfb",
        "slug": slug,
        "name": recipe.get("name", "MPFB Human"),
        "preset": recipe.get("preset", "photoreal"),
        "seed": recipe.get("seed"),
        "triangles": triangles,
        "bones": bones,
        "animations": [baked_clip] if baked_clip else [],
        "photoreal": True,
        "expression": applied_expression,
        "faceunits": faceunit_count,
        "visemes": viseme_count,
        "note": "Rigged human from MPFB2 (GameEngine rig). Idle/walk/run/jump/wave/sit/dance/talk clips baked procedurally (see PIPELINE §10.19-§10.35).",
        # Mirror of the Blender pipeline's meta "output" block so that
        # tools/publish_model.py builds a complete gallery entry.
        "output": {
            "triangles": triangles,
            "bones": bones,
            "animations": ([{"name": baked_clip, "duration_seconds": baked_duration}]
                           if baked_clip else []),
            "draco": False,
            "root_motion": bool(root_motion and baked_clip in ("walk", "run")),
            "expression": applied_expression,
            "faceunits": faceunit_count,
            "visemes": viseme_count,
        },
    }
    with open(os.path.join(args.output_dir, f"{args.file_name}.meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    print(f"MPFB_BUILD_OK glb={glb_path} triangles={triangles} bones={len(bones)} animations={[baked_clip] if baked_clip else []}")


if __name__ == "__main__":
    main()
