// Compares docs/js/params.js (PARAM_DEFS) against the canonical parameter
// specs from blender/recipes.py, supplied as JSON on stdin:
//
//   { "<generator>": { "<param>": { "kind": "float"|"enum"|"bool"|"color",
//       "min": …, "max": …, "values": […]|null, "default": … } } }
//
// Exits non-zero and prints every mismatch. Driven by
// tests/test_schema_sync.py (TestWebSync) so CI fails on web/recipe drift.

import { PARAM_DEFS, GENERATORS } from "../docs/js/params.js";

const raw = await new Promise((resolve) => {
  let data = "";
  process.stdin.setEncoding("utf8");
  process.stdin.on("data", (c) => (data += c));
  process.stdin.on("end", () => resolve(data));
});

let dump;
try {
  dump = JSON.parse(raw);
} catch (e) {
  console.error(`check_web_sync: invalid JSON on stdin: ${e.message}`);
  process.exit(2);
}

const KIND_MAP = { float: "range", int: "range", enum: "select", bool: "bool", color: "color" };
const problems = [];
let compared = 0;

for (const [gen, params] of Object.entries(dump)) {
  const defs = PARAM_DEFS[gen];
  if (!defs) {
    problems.push(`${gen}: missing from PARAM_DEFS`);
    continue;
  }
  const byName = new Map(defs.map((d) => [d.name, d]));
  const clips = params.__clips__;
  if (clips && JSON.stringify((GENERATORS[gen] || {}).clips || []) !== JSON.stringify(clips)) {
    problems.push(`${gen}.clips: web=${JSON.stringify((GENERATORS[gen] || {}).clips)} recipes=${JSON.stringify(clips)}`);
  }
  for (const [name, spec] of Object.entries(params)) {
    if (name.startsWith("__")) continue;
    const def = byName.get(name);
    if (!def) {
      problems.push(`${gen}.${name}: missing from PARAM_DEFS`);
      continue;
    }
    compared++;
    const wantKind = KIND_MAP[spec.kind];
    if (def.kind !== wantKind) {
      problems.push(`${gen}.${name}: kind web=${def.kind} recipes=${spec.kind}`);
      continue;
    }
    if (spec.kind === "float" || spec.kind === "int") {
      if (def.min !== spec.min) problems.push(`${gen}.${name}: min web=${def.min} recipes=${spec.min}`);
      if (def.max !== spec.max) problems.push(`${gen}.${name}: max web=${def.max} recipes=${spec.max}`);
    } else if (spec.kind === "enum") {
      const webValues = (def.options || []).map((o) => o.value);
      if (JSON.stringify(webValues) !== JSON.stringify(spec.values)) {
        problems.push(`${gen}.${name}: values web=${JSON.stringify(webValues)} recipes=${JSON.stringify(spec.values)}`);
      }
    }
    if (def.default !== spec.default) {
      problems.push(`${gen}.${name}: default web=${JSON.stringify(def.default)} recipes=${JSON.stringify(spec.default)}`);
    }
  }
  for (const def of defs) {
    if (def.name === "animation") continue; // handled via clips, not a param def
    if (!(def.name in params)) {
      problems.push(`${gen}.${def.name}: in PARAM_DEFS but not in recipes.py`);
    }
  }
}

if (problems.length) {
  console.error(`check_web_sync: ${problems.length} mismatch(es):`);
  for (const p of problems) console.error(`  - ${p}`);
  process.exit(1);
}
console.log(`check_web_sync OK (${compared} params compared)`);
