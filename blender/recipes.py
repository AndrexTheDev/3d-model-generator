"""Recipe definitions, defaults and validation for the procedural model generator.

This module is pure Python (no ``bpy`` import) so it can be unit-tested with a
stock interpreter and reused by ``tools/make_recipe.py``.  The browser app
mirrors these definitions in ``docs/js/params.js`` — keep them in sync.

A *recipe* is the single hand-off format between the website, GitHub Actions
and Blender::

    {
      "schema_version": 1,
      "name": "Demo Hero",
      "generator": "character",
      "preset": "medium",            # low | medium | high | ultra
      "seed": 42,
      "animation": {"clip": "walk", "fps": 30},
      "params": { ... generator specific values ... }
    }
"""

from __future__ import annotations

import copy
import math
import re
import secrets

SCHEMA_VERSION = 1

GENERATORS = ("character", "robot", "creature", "car", "sword", "tree", "rock", "shield")
PRESETS = ("low", "medium", "high", "ultra")

# Quality presets.  ``subdiv`` is the Subdivision Surface level applied before
# export, ``radial`` the segment count of round parts, ``texture`` the size in
# px of generated PBR textures, ``bevel`` the bevel segment count and
# ``detail`` a 0..1 factor for optional extra geometry (fingers, spokes, ...).
PRESET_TABLE = {
    "low": {
        "label": "Low — game/mobile",
        "subdiv": 1, "radial": 12, "texture": 512, "bevel": 1,
        "detail": 0.0, "target_tris": 35000,
        "description": "Fast, light, best for mobile games and quick iteration.",
    },
    "medium": {
        "label": "Medium — balanced",
        "subdiv": 1, "radial": 20, "texture": 1024, "bevel": 2,
        "detail": 0.5, "target_tris": 90000,
        "description": "Good detail for desktop games, film previz and AR.",
    },
    "high": {
        "label": "High — detailed",
        "subdiv": 2, "radial": 32, "texture": 2048, "bevel": 3,
        "detail": 0.8, "target_tris": 400000,
        "description": "Rich detail, 2K PBR textures, close-up capable. Large files.",
    },
    "ultra": {
        "label": "Ultra — cinematic",
        "subdiv": 2, "radial": 44, "texture": 2048, "bevel": 4,
        "detail": 1.0, "target_tris": 700000,
        "description": "Maximum density and detail. Slowest build, biggest files.",
    },
}

ANIMATION_CLIPS = {
    "character": ("idle", "walk", "run", "wave", "jump", "dance", "sit", "talk"),
    "robot": ("idle", "walk", "wave", "jump", "dance"),
    "creature": ("idle", "walk", "run", "sit", "jump"),
    "car": ("idle", "drive", "turntable"),
    "sword": ("idle", "spin", "float"),
    "shield": ("idle", "spin", "float"),
    "tree": ("idle", "sway", "spin"),
    "rock": ("idle", "spin", "float"),
}

# Parameter specs: name -> (kind, min, max, default)
# kind is one of "float", "int", "bool", "color", "enum".  For enums the
# (min, max) slot holds the tuple of allowed values.
def _f(lo, hi, default):
    return ("float", lo, hi, default)


def _i(lo, hi, default):
    return ("int", lo, hi, default)


def _enum(values, default):
    return ("enum", tuple(values), None, default)


def _color(default):
    return ("color", None, None, default)


def _b(default):
    return ("bool", None, None, default)


PARAM_SPECS = {
    "character": {
        "height": _f(1.2, 2.2, 1.75),
        "muscle": _f(0.0, 1.0, 0.45),
        "body_weight": _f(0.0, 1.0, 0.35),
        "head_size": _f(0.8, 1.35, 1.0),
        "shoulder_width": _f(0.75, 1.45, 1.0),
        "hip_width": _f(0.7, 1.5, 0.95),
        "leg_ratio": _f(0.38, 0.58, 0.48),
        "skin_tone": _color("#c68863"),
        "eye_color": _color("#4a3220"),
        "nose_size": _f(0.7, 1.6, 1.0),
        "jaw_width": _f(0.8, 1.3, 1.0),
        "hair_style": _enum(
            ("short", "long", "ponytail", "bun", "mohawk", "curly", "bald"), "short"
        ),
        "hair_color": _color("#2b211c"),
        "hair_length": _f(0.0, 1.0, 0.5),
        "beard": _enum(("none", "short", "full"), "none"),
        "glasses": _enum(("none", "round", "square", "shades"), "none"),
        "outfit": _enum(
            ("casual", "sport", "formal", "fantasy", "armor", "dress", "scifi", "rogue", "mage"), "casual"
        ),
        "top_color": _color("#3f7fbf"),
        "bottom_color": _color("#2e3440"),
        "shoe_color": _color("#e8e8e8"),
        "root_motion": _b(False),
        "animation": _enum(ANIMATION_CLIPS["character"], "idle"),
    },
    "robot": {
        "height": _f(1.1, 2.4, 1.8),
        "bulk": _f(0.0, 1.0, 0.5),
        "head_style": _enum(("round", "box", "visor"), "round"),
        "antenna": _f(0.0, 1.0, 0.6),
        "primary_color": _color("#8fa3b8"),
        "accent_color": _color("#ff8c42"),
        "glow_color": _color("#59d8ff"),
        "arm_tool": _enum(("hands", "claws", "blaster"), "hands"),
        "leg_style": _enum(("biped", "digitigrade"), "biped"),
        "backpack": _enum(("none", "box", "tanks"), "box"),
        "root_motion": _b(False),
        "animation": _enum(ANIMATION_CLIPS["robot"], "idle"),
    },
    "creature": {
        "size": _f(0.8, 3.2, 1.6),
        "bulk": _f(0.0, 1.0, 0.5),
        "neck_length": _f(0.0, 1.0, 0.4),
        "head_size": _f(0.7, 1.5, 1.0),
        "leg_length": _f(0.0, 1.0, 0.5),
        "tail_style": _enum(("none", "short", "long", "club", "spade"), "long"),
        "tail_length": _f(0.0, 1.0, 0.6),
        "horns": _enum(("none", "small", "large", "antlers"), "small"),
        "ears": _enum(("pointy", "floppy", "round", "none"), "pointy"),
        "spikes": _f(0.0, 1.0, 0.0),
        "mane": _enum(("none", "short", "long"), "none"),
        "fur_color": _color("#8a6b4a"),
        "belly_color": _color("#d9c7a7"),
        "wings": _enum(("none", "small", "large"), "none"),
        "root_motion": _b(False),
        "animation": _enum(ANIMATION_CLIPS["creature"], "idle"),
    },
    "car": {
        "length": _f(3.0, 6.0, 4.3),
        "width": _f(1.5, 2.2, 1.85),
        "body_height": _f(0.45, 0.95, 0.62),
        "cabin_pos": _f(-0.35, 0.35, 0.0),
        "wheel_size": _f(0.7, 1.4, 1.0),
        "style": _enum(("sedan", "suv", "sports", "pickup"), "sedan"),
        "color": _color("#b03030"),
        "glass_tint": _color("#18222e"),
        "spoiler": _f(0.0, 1.0, 0.0),
        "bullbar": _b(False),
        "roof_box": _b(False),
        "rim_color": _color("#c8ccd2"),
        "animation": _enum(ANIMATION_CLIPS["car"], "idle"),
    },
    "sword": {
        "blade_length": _f(0.5, 1.6, 1.0),
        "blade_width": _f(0.04, 0.12, 0.07),
        "curve": _f(0.0, 1.0, 0.15),
        "blade_style": _enum(("straight", "curved", "dagger"), "straight"),
        "guard_style": _enum(("cross", "round", "gem"), "cross"),
        "grip_color": _color("#5a3a22"),
        "blade_color": _color("#c9ced6"),
        "gem_color": _color("#e03a4e"),
        "animation": _enum(ANIMATION_CLIPS["sword"], "idle"),
    },
    "tree": {
        "height": _f(1.5, 8.0, 3.5),
        "trunk_thickness": _f(0.5, 1.8, 1.0),
        "branches": _i(0, 12, 5),
        "foliage_density": _f(0.0, 1.0, 0.6),
        "style": _enum(("leafy", "pine", "cherry", "autumn"), "leafy"),
        "leaf_color": _color("#4a7c3a"),
        "leaf_color_2": _color("#6fa653"),
        "animation": _enum(ANIMATION_CLIPS["tree"], "idle"),
    },
    "shield": {
        "shape": _enum(("round", "kite", "heater", "tower"), "heater"),
        "size": _f(0.35, 1.0, 0.62),
        "curvature": _f(0.0, 1.0, 0.5),
        "boss": _enum(("none", "dome", "spike"), "dome"),
        "emblem": _enum(("none", "cross", "stripe", "disc"), "cross"),
        "face_color": _color("#7a2e2e"),
        "rim_color": _color("#b08d3e"),
        "emblem_color": _color("#e8e3d0"),
        "animation": _enum(ANIMATION_CLIPS["shield"], "idle"),
    },
    "rock": {
        "type": _enum(("rock", "crystal", "cluster"), "rock"),
        "size": _f(0.3, 3.0, 1.2),
        "jagged": _f(0.0, 1.0, 0.5),
        "color": _color("#8d8577"),
        "crystal_color": _color("#7a5fd0"),
        "animation": _enum(ANIMATION_CLIPS["rock"], "idle"),
    },
}

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(text, fallback="model"):
    slug = _SLUG_RE.sub("-", str(text or "").lower()).strip("-")
    return slug[:48] or fallback


def random_seed():
    return secrets.randbelow(2**31 - 1)


def _clamp_value(spec, value, default):
    kind, lo, hi, spec_default = spec
    if kind == "float":
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = spec_default
        if isinstance(value, float) and math.isnan(value):
            value = spec_default
        return max(lo, min(hi, value))
    if kind == "int":
        try:
            value = int(round(float(value)))
        except (TypeError, ValueError):
            value = spec_default
        return max(lo, min(hi, value))
    if kind == "enum":
        return value if value in lo else default
    if kind == "color":
        if isinstance(value, str) and _HEX_RE.match(value.strip()):
            return value.strip().lower()
        return default
    if kind == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in ("true", "1", "yes", "on"):
                return True
            if lowered in ("false", "0", "no", "off", ""):
                return False
            return default
        if isinstance(value, (int, float)):
            return bool(value)
        return default
    return default


def default_params(generator):
    return {name: spec[3] for name, spec in PARAM_SPECS[generator].items()}


def normalize_recipe(raw):
    """Validate/clamp an untrusted recipe dict into a safe canonical recipe."""
    if not isinstance(raw, dict):
        raw = {}
    generator = raw.get("generator", "character")
    if generator not in GENERATORS:
        generator = "character"
    preset = raw.get("preset", "medium")
    if preset not in PRESETS:
        preset = "medium"
    try:
        seed = int(raw.get("seed", 42))
    except (TypeError, ValueError):
        seed = 42
    seed = seed % (2**31 - 1)

    specs = PARAM_SPECS[generator]
    merged_defaults = default_params(generator)
    # Legacy/flat recipes may carry params at top level; accept both.
    incoming = {}
    if isinstance(raw.get("params"), dict):
        incoming.update(raw["params"])
    for key in specs:
        if key == "animation":
            continue  # handled below; raw["animation"] is a dict {clip, fps}
        if key in raw:
            incoming[key] = raw[key]
    if isinstance(raw.get("animation"), str):
        incoming["animation"] = raw["animation"]

    params = {}
    for name, spec in specs.items():
        default = merged_defaults[name]
        params[name] = _clamp_value(spec, incoming.get(name, default), default)

    animation = raw.get("animation") if isinstance(raw.get("animation"), dict) else {}
    # Precedence: explicit params.animation, then animation.clip, then default.
    clip = "idle"
    for candidate in (incoming.get("animation"), animation.get("clip")):
        if candidate in ANIMATION_CLIPS[generator]:
            clip = candidate
            break
    if clip not in ANIMATION_CLIPS[generator]:
        clip = ANIMATION_CLIPS[generator][0]
    params["animation"] = clip
    try:
        fps = int(animation.get("fps", 30))
    except (TypeError, ValueError):
        fps = 30
    fps = max(12, min(60, fps))

    name = str(raw.get("name") or "Untitled Model").strip()[:80] or "Untitled Model"
    return {
        "schema_version": SCHEMA_VERSION,
        "name": name,
        "slug": slugify(name),
        "generator": generator,
        "preset": preset,
        "seed": seed,
        "draco": _clamp_value(("bool", None, None, False), raw.get("draco", False), False),
        "animation": {"clip": clip, "fps": fps},
        "params": params,
    }


def explicit_param_errors(generator, params):
    """Strict validation for *explicit* user params (CLI ``--set`` /
    ``--params-json``), as opposed to untrusted recipe files which
    ``normalize_recipe`` deliberately repairs by clamping/falling back.

    Returns a list of human-readable error strings (empty when valid).
    Unknown keys, invalid enum values, wrong types, non-finite numbers,
    out-of-range numbers and malformed colors are all reported, so a
    typo in a script fails loudly instead of silently building the
    default model (beta-test finding F1, PIPELINE §10.43).
    """
    errors = []
    specs = PARAM_SPECS.get(generator)
    if specs is None:
        return [f"unknown generator {generator!r}"]
    if not isinstance(params, dict):
        return [f"params must be an object, got {type(params).__name__}"]
    for name, value in params.items():
        spec = specs.get(name)
        if spec is None:
            valid = ", ".join(sorted(specs))
            errors.append(
                f"unknown parameter {name!r} for generator {generator!r} (valid: {valid})"
            )
            continue
        kind, lo, hi, _default = spec
        if kind == "enum":
            if value not in lo:
                errors.append(
                    f"parameter {name!r} must be one of {list(lo)}, got {value!r}"
                )
        elif kind in ("float", "int"):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                errors.append(f"parameter {name!r} must be a number, got {value!r}")
            elif not math.isfinite(value):
                errors.append(f"parameter {name!r} must be finite, got {value!r}")
            elif not (lo <= value <= hi):
                errors.append(
                    f"parameter {name!r}={value!r} is outside the valid range [{lo}, {hi}]"
                )
        elif kind == "bool":
            if not isinstance(value, bool) and value not in (0, 1):
                errors.append(f"parameter {name!r} must be true or false, got {value!r}")
        elif kind == "color":
            if not (isinstance(value, str) and _HEX_RE.match(value.strip())):
                errors.append(
                    f"parameter {name!r} must be a #rrggbb color, got {value!r}"
                )
    return errors


def preset_config(preset):
    return dict(PRESET_TABLE.get(preset, PRESET_TABLE["medium"]))
