// Parameter definitions for the ModelForge web app.
// Mirrors blender/recipes.py — keep the two in sync.

export const PRESETS = {
  low:    { label: "Low",    sub: "Mobile / game",   targetTris: 35000,  radial: 12, detail: 0.0 },
  medium: { label: "Medium", sub: "Balanced",        targetTris: 90000,  radial: 20, detail: 0.5 },
  high:   { label: "High",   sub: "Detailed",        targetTris: 400000, radial: 32, detail: 0.8 },
  ultra:  { label: "Ultra",  sub: "Cinematic",       targetTris: 700000, radial: 44, detail: 1.0 },
};

export const GENERATORS = {
  character: {
    label: "Character", icon: "person",
    blurb: "Customisable human with face, hair, outfits and animation.",
    clips: ["idle", "walk", "run", "wave", "jump", "dance", "sit", "talk"],
  },
  robot: {
    label: "Robot", icon: "robot",
    blurb: "Mechanical humanoid with visor, antenna and arm tools.",
    clips: ["idle", "walk", "wave", "jump", "dance"],
  },
  creature: {
    label: "Creature", icon: "creature",
    blurb: "Quadruped animal with horns, antlers, spikes and tail.",
    clips: ["idle", "walk", "run", "sit", "jump"],
  },
  car: {
    label: "Car", icon: "car",
    blurb: "Sedan, SUV, sports car or pickup with spinning wheels.",
    clips: ["idle", "drive", "turntable"],
  },
  sword: {
    label: "Sword", icon: "sword",
    blurb: "Blade with curved profile, guard styles and gem pommel.",
    clips: ["idle", "spin", "float"],
  },
  tree: {
    label: "Tree", icon: "tree",
    blurb: "Leafy, pine, cherry or autumn tree with recursive branches.",
    clips: ["idle", "sway", "spin"],
  },
  rock: {
    label: "Rock & Crystal", icon: "gem",
    blurb: "Jagged rock, crystal or crystal cluster.",
    clips: ["idle", "spin", "float"],
  },
  shield: {
    label: "Shield", icon: "shield",
    blurb: "Round, kite, heater or tower shield with boss and emblem.",
    clips: ["idle", "spin", "float"],
  },
};

// icons: inline SVG path data (24x24, stroke style), drawn by the app.
export const ICONS = {
  person: "M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-7 9c0-3.3 3.1-5 7-5s7 1.7 7 5",
  robot: "M5 8h14v8a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V8Zm7-4v3M12 4a1 1 0 1 0 0 .01M8.5 12h.01M15.5 12h.01M3 13v-1m18 1v-1M8 21h8",
  creature: "M4 16c-1-4 1-8 5-9l4-1c3 0 5 2 5 5l-1 4c-.3 1.2-1.4 2-2.7 2H7c-1.4 0-2.7-.4-3-1ZM6 21l1-4m11 4-1-4M8 10h.01M14 9h.01",
  car: "M4 17v-4l2-5h12l2 5v4M4 17h16M4 17a2 2 0 0 1 5 0h6a2 2 0 0 1 5 0M7 12h10M7.5 15.2h.01M16.5 15.2h.01",
  sword: "M5 19 15 9M14 4h.01M13 3l8 8-5 5-8-8 5-5ZM8 16l-3 3",
  shield: "M12 3l7 2v6c0 5-3 8.5-7 10-4-1.5-7-5-7-10V5l7-2Zm0 4v8M8.5 11h7",
  tree: "M12 3 7 10h3l-4 6h12l-4-6h3l-5-7ZM12 16v5M8 21h8",
  gem: "M7 3h10l4 6-9 12L3 9l4-6ZM3 9h18M12 21 8 9l2.5-6M12 21l4-12L13.5 3",
  dice: "M5 5h14v14H5zM8.5 8.5h.01M15.5 8.5h.01M12 12h.01M8.5 15.5h.01M15.5 15.5h.01",
  play: "M8 5v14l11-7z",
  pause: "M8 5v14M16 5v14",
  download: "M12 4v11m0 0 4-4m-4 4-4-4M5 20h14",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  cube: "M12 2.5 20 7v10l-8 4.5L4 17V7l8-4.5ZM4 7l8 4.5L20 7M12 11.5V21",
  rocket: "M12 15c5-4 7-8.5 7-12-3.5 0-8 2-12 7l-3 7 7-3Zm0 0-3-3m3 3 4.5-4.5M5 19c-1 1-3 1-3 1s0-2 1-3",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  eye: "M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6ZM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z",
  rotate: "M20 12a8 8 0 1 1-2.3-5.6M20 4v4h-4",
  wire: "M12 2.5 20 7v10l-8 4.5L4 17V7l8-4.5ZM4 7l8 4.5L20 7M12 11.5V21M12 11.5 4 16m8-4.5 8 4.5",
  save: "M5 3h11l5 5v13H5zM8 3v5h8V3M8 21v-7h8v7",
  trash: "M4 7h16M9 7V4h6v3m-8 0 1 13h8l1-13",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm7.4-3a7.4 7.4 0 0 0-.1-1.2l2-1.5-2-3.4-2.3 1a7.5 7.5 0 0 0-2-1.2L14.6 3H9.4L9 5.7a7.5 7.5 0 0 0-2 1.2l-2.3-1-2 3.4 2 1.5a7.4 7.4 0 0 0 0 2.4l-2 1.5 2 3.4 2.3-1a7.5 7.5 0 0 0 2 1.2l.4 2.7h5.2l.4-2.7a7.5 7.5 0 0 0 2-1.2l2.3 1 2-3.4-2-1.5c.06-.4.1-.8.1-1.2Z",
  check: "M4 12.5 9.5 18 20 6.5",
  link: "M10 14a4 4 0 0 0 6 0l3-3a4 4 0 1 0-6-6l-1.5 1.5M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 1 0 6 6l1.5-1.5",
  external: "M14 4h6v6M20 4 11 13M9 5H5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-4",
};

// kind: range | select | color
const F = (name, label, group, min, max, step, def, fmt) =>
  ({ name, label, group, kind: "range", min, max, step, default: def, fmt: fmt || "" });
const E = (name, label, group, options, def) =>
  ({ name, label, group, kind: "select", options, default: def });
const C = (name, label, group, def) =>
  ({ name, label, group, kind: "color", default: def });
const B = (name, label, group, def) =>
  ({ name, label, group, kind: "bool", default: def });
const opt = (v, l) => ({ value: v, label: l || v });

export const PARAM_DEFS = {
  character: [
    F("height", "Height", "Body", 1.2, 2.2, 0.01, 1.75, " m"),
    F("muscle", "Muscle", "Body", 0, 1, 0.01, 0.45),
    F("body_weight", "Body weight", "Body", 0, 1, 0.01, 0.35),
    F("head_size", "Head size", "Body", 0.8, 1.35, 0.01, 1.0),
    F("shoulder_width", "Shoulder width", "Body", 0.75, 1.45, 0.01, 1.0),
    F("hip_width", "Hip width", "Body", 0.7, 1.5, 0.01, 0.95),
    F("leg_ratio", "Leg length", "Body", 0.38, 0.58, 0.01, 0.48),
    C("skin_tone", "Skin tone", "Face & skin", "#c68863"),
    C("eye_color", "Eye colour", "Face & skin", "#4a3220"),
    F("nose_size", "Nose size", "Face & skin", 0.7, 1.6, 0.01, 1.0),
    F("jaw_width", "Jaw width", "Face & skin", 0.8, 1.3, 0.01, 1.0),
    E("glasses", "Glasses", "Face & skin", ["none", "round", "square", "shades"].map((v) => opt(v)), "none"),
    E("hair_style", "Hair style", "Hair", ["short", "long", "ponytail", "bun", "mohawk", "curly", "bald"].map((v) => opt(v)), "short"),
    C("hair_color", "Hair colour", "Hair", "#2b211c"),
    F("hair_length", "Hair length", "Hair", 0, 1, 0.01, 0.5),
    E("beard", "Beard", "Hair", ["none", "short", "full"].map((v) => opt(v)), "none"),
    E("outfit", "Outfit", "Outfit", ["casual", "sport", "formal", "fantasy", "armor", "dress", "scifi", "rogue", "mage"].map((v) => opt(v, { casual: "Casual (tee + pants)", sport: "Sport", formal: "Formal (shirt + blazer)", fantasy: "Fantasy (tunic + boots)", armor: "Armor + helmet", dress: "Dress", scifi: "Sci-fi suit", rogue: "Rogue (hood + cloak)", mage: "Mage (robe + hat)" }[v])), "casual"),
    C("top_color", "Top colour", "Outfit", "#3f7fbf"),
    C("bottom_color", "Bottom colour", "Outfit", "#2e3440"),
    C("shoe_color", "Shoes / accent", "Outfit", "#e8e8e8"),
    B("root_motion", "Root motion (walk/run)", "Motion", false),
  ],
  robot: [
    F("height", "Height", "Body", 1.1, 2.4, 0.01, 1.8, " m"),
    F("bulk", "Bulk", "Body", 0, 1, 0.01, 0.5),
    E("head_style", "Head style", "Body", ["round", "box", "visor"].map((v) => opt(v)), "round"),
    F("antenna", "Antenna", "Body", 0, 1, 0.01, 0.6),
    E("arm_tool", "Arm tool", "Body", [opt("hands"), opt("claws"), opt("blaster")], "hands"),
    E("leg_style", "Legs", "Body", [opt("biped"), opt("digitigrade")], "biped"),
    E("backpack", "Backpack", "Body", [opt("none"), opt("box"), opt("tanks")], "box"),
    C("primary_color", "Body colour", "Colours", "#8fa3b8"),
    C("accent_color", "Accent colour", "Colours", "#ff8c42"),
    C("glow_color", "Glow colour", "Colours", "#59d8ff"),
    B("root_motion", "Root motion (walk/run)", "Motion", false),
  ],
  creature: [
    F("size", "Size", "Body", 0.8, 3.2, 0.01, 1.6, " m"),
    F("bulk", "Bulk", "Body", 0, 1, 0.01, 0.5),
    F("neck_length", "Neck length", "Body", 0, 1, 0.01, 0.4),
    F("head_size", "Head size", "Body", 0.7, 1.5, 0.01, 1.0),
    F("leg_length", "Leg length", "Body", 0, 1, 0.01, 0.5),
    F("tail_length", "Tail length", "Body", 0, 1, 0.01, 0.6),
    E("tail_style", "Tail style", "Body", ["none", "short", "long", "club", "spade"].map((v) => opt(v)), "long"),
    F("spikes", "Back spikes", "Body", 0, 1, 0.01, 0.0),
    E("mane", "Mane", "Body", [opt("none"), opt("short"), opt("long")], "none"),
    E("horns", "Horns", "Features", ["none", "small", "large", "antlers"].map((v) => opt(v)), "small"),
    E("ears", "Ears", "Features", ["pointy", "floppy", "round", "none"].map((v) => opt(v)), "pointy"),
    C("fur_color", "Fur colour", "Colours", "#8a6b4a"),
    C("belly_color", "Belly colour", "Colours", "#d9c7a7"),
    E("wings", "Wings", "Features", ["none", "small", "large"].map((v) => opt(v)), "none"),
    B("root_motion", "Root motion (walk/run)", "Motion", false),
  ],
  car: [
    E("style", "Style", "Body", ["sedan", "suv", "sports", "pickup"].map((v) => opt(v, v.toUpperCase())), "sedan"),
    F("length", "Length", "Body", 3.0, 6.0, 0.05, 4.3, " m"),
    F("width", "Width", "Body", 1.5, 2.2, 0.01, 1.85, " m"),
    F("body_height", "Body height", "Body", 0.45, 0.95, 0.01, 0.62, " m"),
    F("cabin_pos", "Cabin position", "Body", -0.35, 0.35, 0.01, 0.0),
    F("wheel_size", "Wheel size", "Body", 0.7, 1.4, 0.01, 1.0),
    F("spoiler", "Spoiler", "Body", 0, 1, 0.01, 0.0),
    B("bullbar", "Front bull bar", "Body", false),
    B("roof_box", "Roof box", "Body", false),
    C("color", "Paint colour", "Colours", "#b03030"),
    C("glass_tint", "Glass tint", "Colours", "#18222e"),
    C("rim_color", "Rim colour", "Colours", "#c8ccd2"),
  ],
  sword: [
    F("blade_length", "Blade length", "Blade", 0.5, 1.6, 0.01, 1.0, " m"),
    F("blade_width", "Blade width", "Blade", 0.04, 0.12, 0.005, 0.07, " m"),
    E("blade_style", "Blade style", "Blade", ["straight", "curved", "dagger"].map((v) => opt(v)), "straight"),
    F("curve", "Blade curve", "Blade", 0, 1, 0.01, 0.15),
    E("guard_style", "Guard style", "Hilt", ["cross", "round", "gem"].map((v) => opt(v)), "cross"),
    C("grip_color", "Grip colour", "Hilt", "#5a3a22"),
    C("blade_color", "Blade colour", "Colours", "#c9ced6"),
    C("gem_color", "Gem colour", "Colours", "#e03a4e"),
  ],
  tree: [
    E("style", "Tree type", "Shape", [opt("leafy"), opt("pine"), opt("cherry"), opt("autumn")], "leafy"),
    F("height", "Height", "Shape", 1.5, 8.0, 0.1, 3.5, " m"),
    F("trunk_thickness", "Trunk thickness", "Shape", 0.5, 1.8, 0.01, 1.0),
    F("branches", "Branches", "Shape", 0, 12, 1, 5),
    F("foliage_density", "Foliage density", "Shape", 0, 1, 0.01, 0.6),
    C("leaf_color", "Leaf colour", "Colours", "#4a7c3a"),
    C("leaf_color_2", "Leaf colour 2", "Colours", "#6fa653"),
  ],
  rock: [
    E("type", "Type", "Shape", [opt("rock"), opt("crystal"), opt("cluster")], "rock"),
    F("size", "Size", "Shape", 0.3, 3.0, 0.05, 1.2, " m"),
    F("jagged", "Jaggedness", "Shape", 0, 1, 0.01, 0.5),
    C("color", "Rock colour", "Colours", "#8d8577"),
    C("crystal_color", "Crystal colour", "Colours", "#7a5fd0"),
  ],
  shield: [
    E("shape", "Shape", "Shape", ["round", "kite", "heater", "tower"].map((v) => opt(v)), "heater"),
    F("size", "Size", "Shape", 0.35, 1.0, 0.01, 0.62, " m"),
    F("curvature", "Curvature", "Shape", 0, 1, 0.01, 0.5),
    E("boss", "Boss", "Details", ["none", "dome", "spike"].map((v) => opt(v)), "dome"),
    E("emblem", "Emblem", "Details", ["none", "cross", "stripe", "disc"].map((v) => opt(v)), "cross"),
    C("face_color", "Face colour", "Colours", "#7a2e2e"),
    C("rim_color", "Rim colour", "Colours", "#b08d3e"),
    C("emblem_color", "Emblem colour", "Colours", "#e8e3d0"),
  ],
};

export function defaultParams(generator) {
  const out = {};
  for (const def of PARAM_DEFS[generator] || []) out[def.name] = def.default;
  out.animation = (GENERATORS[generator]?.clips || ["idle"])[0];
  return out;
}

export function formatValue(def, value) {
  if (def.kind === "range") {
    const num = def.step >= 1 ? String(Math.round(value)) : Number(value).toFixed(2);
    return num + (def.fmt || "");
  }
  return String(value);
}
