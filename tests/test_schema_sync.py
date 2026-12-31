"""Keep schema/recipe.schema.json in sync with blender/recipes.py.

The schema is the public contract for recipe files (website, CLI users,
external tooling). Drift here would silently break validation for users,
so CI fails if ranges/enums fall out of sync.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
RECIPES_PATH = os.path.join(HERE, "..", "blender", "recipes.py")
SCHEMA_PATH = os.path.join(HERE, "..", "schema", "recipe.schema.json")
EXAMPLES_DIR = os.path.join(HERE, "..", "examples")

spec = importlib.util.spec_from_file_location("pmg_recipes", RECIPES_PATH)
recipes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recipes)


class TestSchemaSync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SCHEMA_PATH, encoding="utf-8") as fh:
            cls.schema = json.load(fh)

    def test_generator_enum_matches(self):
        enum = self.schema["properties"]["generator"]["enum"]
        self.assertEqual(enum, list(recipes.GENERATORS))

    def test_every_generator_has_a_def(self):
        for gen in recipes.GENERATORS:
            self.assertIn(gen, self.schema["$defs"], gen)
            self.assertIn(gen, recipes.PARAM_SPECS, gen)

    def test_param_ranges_and_enums_match(self):
        for gen, specs in recipes.PARAM_SPECS.items():
            props = self.schema["$defs"][gen]["properties"]
            for name, (kind, lo, hi, _default) in specs.items():
                self.assertIn(name, props, f"{gen}.{name} missing from schema")
                sp = props[name]
                if kind in ("float", "int"):
                    self.assertEqual(sp.get("minimum"), lo, f"{gen}.{name} minimum")
                    self.assertEqual(sp.get("maximum"), hi, f"{gen}.{name} maximum")
                elif kind == "enum":
                    self.assertEqual(sp.get("enum"), list(lo), f"{gen}.{name} enum")
                elif kind == "bool":
                    self.assertEqual(sp.get("type"), "boolean", f"{gen}.{name} type")
                elif kind == "color":
                    self.assertEqual(sp.get("type"), "string", f"{gen}.{name} type")
            for name in props:
                self.assertIn(name, specs, f"{gen}.{name} in schema but not in recipes.py")

    def test_all_examples_normalize(self):
        for fname in sorted(os.listdir(EXAMPLES_DIR)):
            if not fname.endswith(".json"):
                continue
            with open(os.path.join(EXAMPLES_DIR, fname), encoding="utf-8") as fh:
                raw = json.load(fh)
            normalized = recipes.normalize_recipe(raw)
            self.assertEqual(normalized["generator"], raw.get("generator", "character"), fname)


class TestWebSync(unittest.TestCase):
    """docs/js/params.js must numerically mirror blender/recipes.py.

    Runs tools/check_web_sync.mjs under Node; skipped when Node is absent
    (CI always provides it)."""

    def test_web_params_match_recipes(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        dump = {}
        for gen, specs in recipes.PARAM_SPECS.items():
            # "animation" is not a web param def; the clip list is compared instead.
            dump[gen] = {"__clips__": list(recipes.ANIMATION_CLIPS[gen])}
            for name, (kind, lo, hi, default) in specs.items():
                if name == "animation":
                    continue
                dump[gen][name] = {
                    "kind": kind,
                    "min": lo if kind in ("float", "int") else None,
                    "max": hi if kind in ("float", "int") else None,
                    "values": list(lo) if kind == "enum" else None,
                    "default": default,
                }
        script = os.path.join(HERE, "..", "tools", "check_web_sync.mjs")
        proc = subprocess.run(
            [node, script],
            input=json.dumps(dump),
            capture_output=True,
            text=True,
            cwd=os.path.join(HERE, ".."),
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
