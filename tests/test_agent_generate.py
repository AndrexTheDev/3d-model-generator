"""Tests for the headless agent CLI (tools/agent_generate.py).

These cover the no-Blender paths (recipe building, dry run, environment
detection) so they pass in plain-Python CI without bpy installed. The full
generation path is exercised by the build-smoke CI job and locally with the
bpy wheel (see docs/PIPELINE.md 10.15).
"""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT_PATH = os.path.join(HERE, "..", "tools", "agent_generate.py")

spec = importlib.util.spec_from_file_location("pmg_agent_generate", AGENT_PATH)
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)
recipes = agent.load_recipes()


def run_main(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = agent.main(argv)
    return code, json.loads(buf.getvalue())


class TestCoerceAndSetParsing(unittest.TestCase):
    def test_coerce_types(self):
        self.assertIs(agent.coerce("true"), True)
        self.assertIs(agent.coerce("FALSE"), False)
        self.assertEqual(agent.coerce("3"), 3)
        self.assertEqual(agent.coerce("1.5"), 1.5)
        self.assertEqual(agent.coerce("#2050a0"), "#2050a0")

    def test_parse_set_items(self):
        params = agent.parse_set_items(["glasses=shades", "jaw_width=1.2", "bullbar=true"])
        self.assertEqual(params["glasses"], "shades")
        self.assertAlmostEqual(params["jaw_width"], 1.2)
        self.assertIs(params["bullbar"], True)

    def test_parse_set_items_params_json(self):
        params = agent.parse_set_items(["seed_note=x"], '{"seed": 9}')
        self.assertEqual(params["seed"], 9)
        self.assertEqual(params["seed_note"], "x")


class TestRecipeBuilding(unittest.TestCase):
    def test_build_recipe_normalizes(self):
        r = agent.build_recipe(recipes, generator="car", preset="low", name="T",
                               seed=1, animation="idle", fps=30,
                               params={"bullbar": True}, draco=False)
        self.assertTrue(r["params"]["bullbar"])
        self.assertFalse(r["params"]["roof_box"])
        self.assertEqual(r["slug"], "t")

    def test_randomize_params_deterministic_and_in_range(self):
        a = agent.randomize_params(recipes, "creature", seed=7)
        b = agent.randomize_params(recipes, "creature", seed=7)
        self.assertEqual(a, b)
        c = agent.randomize_params(recipes, "creature", seed=8)
        spec = recipes.PARAM_SPECS["creature"]
        self.assertEqual(set(a), {k for k in spec if k != "animation"})
        for name, (kind, lo, hi, _d) in spec.items():
            if name == "animation":
                continue
            if kind == "float":
                self.assertGreaterEqual(a[name], lo, name)
                self.assertLessEqual(a[name], hi, name)
            elif kind == "enum":
                self.assertIn(a[name], lo, name)
        self.assertTrue(any(a[k] != c[k] for k in a if isinstance(a[k], float)))


class TestMainDryRunAndEnv(unittest.TestCase):
    def test_dry_run_writes_recipe_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload = run_main([
                "--dry-run", "--generator", "car", "--preset", "low", "--seed", "3",
                "--set", "bullbar=true", "--out-dir", tmp,
            ])
            self.assertEqual(code, 0)
            self.assertEqual(payload["status"], "dry-run")
            item = payload["results"][0]
            self.assertEqual(item["status"], "dry-run")
            self.assertTrue(item["params"]["bullbar"])
            self.assertTrue(os.path.exists(item["recipe"]))
            with open(item["recipe"], encoding="utf-8") as fh:
                written = json.load(fh)
            self.assertEqual(written["params"]["bullbar"], True)
            self.assertEqual(written["seed"], 3)

    def test_dry_run_batch_random(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload = run_main([
                "--dry-run", "--generator", "rock", "--seed", "20",
                "--count", "3", "--random-params", "--out-dir", tmp,
            ])
            self.assertEqual(code, 0)
            self.assertEqual(len(payload["results"]), 3)
            seeds = [r["seed"] for r in payload["results"]]
            self.assertEqual(seeds, [20, 21, 22])
            for r in payload["results"]:
                self.assertTrue(os.path.exists(r["recipe"]))

    def test_missing_environment_exit_2(self):
        fake_env = {"mode": "none", "bpy": False, "blender_binary": None}
        with mock.patch.object(agent, "detect_environment", return_value=fake_env):
            with tempfile.TemporaryDirectory() as tmp:
                code, payload = run_main(["--generator", "car", "--out-dir", tmp])
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "environment_missing")
        self.assertIn("hint", payload)

    def test_random_params_with_recipe_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe_path = os.path.join(tmp, "r.json")
            with open(recipe_path, "w", encoding="utf-8") as fh:
                json.dump({"generator": "rock"}, fh)
            code, payload = run_main([
                "--recipe", recipe_path, "--random-params", "--out-dir", tmp,
            ])
        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "invalid_arguments")

    def test_invalid_set_param_rejected(self):
        # Beta finding F1: explicit --set typos must fail loudly (exit 1,
        # JSON payload) instead of silently building the default model.
        with tempfile.TemporaryDirectory() as tmp:
            code, payload = run_main([
                "--generator", "car", "--set", "body_style=suv",
                "--dry-run", "--out-dir", tmp,
            ])
        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "invalid_arguments")
        self.assertIn("body_style", payload["error"])

        with tempfile.TemporaryDirectory() as tmp:
            code, payload = run_main([
                "--generator", "character", "--set", "hair_style=purple-spiky",
                "--dry-run", "--out-dir", tmp,
            ])
        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "invalid_arguments")

    def test_broken_params_json_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload = run_main([
                "--generator", "character", "--params-json", "{broken",
                "--dry-run", "--out-dir", tmp,
            ])
        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "invalid_arguments")

    def test_effective_argv_strips_blender_args(self):
        self.assertEqual(
            agent._effective_argv(["-b", "--python", "x.py", "--", "--generator", "car"]),
            ["--generator", "car"])
        self.assertEqual(agent._effective_argv(["--generator", "car"]), ["--generator", "car"])



class TestIntrospection(unittest.TestCase):
    def test_list_generators(self):
        code, payload = run_main(["--list-generators"])
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "ok")
        names = [g["generator"] for g in payload["generators"]]
        self.assertEqual(names, list(recipes.GENERATORS))
        char = next(g for g in payload["generators"] if g["generator"] == "character")
        self.assertIn("walk", char["clips"])
        self.assertGreater(char["param_count"], 10)
        self.assertEqual(payload["presets"], ["low", "medium", "high", "ultra"])

    def test_describe_character(self):
        code, payload = run_main(["--describe", "character"])
        self.assertEqual(code, 0)
        self.assertEqual(payload["generator"], "character")
        height = payload["params"]["height"]
        self.assertEqual(height["type"], "float")
        self.assertEqual((height["min"], height["max"]), (1.2, 2.2))
        glasses = payload["params"]["glasses"]
        self.assertEqual(glasses["type"], "enum")
        self.assertIn("shades", glasses["values"])
        self.assertIn("run", payload["clips"])

    def test_doctor_report(self):
        with mock.patch.dict(agent.os.environ, {}, clear=False):
            code, payload = run_main(["--doctor"])
        self.assertIn(payload["status"], ("ok", "environment_missing"))
        self.assertIn("mode", payload["environment"])
        self.assertIn("python", payload)
        # exit code mirrors readiness: 0 when Blender can be driven, else 2
        self.assertEqual(code, 0 if payload["environment"]["mode"] != "none" else 2)

    def test_describe_unknown_generator(self):
        code, payload = run_main(["--describe", "spaceship"])
        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "invalid_arguments")


class TestProfiles(unittest.TestCase):
    def test_list_profiles(self):
        code, payload = run_main(["--list-profiles"])
        self.assertEqual(code, 0)
        names = [p["name"] for p in payload["profiles"]]
        self.assertIn("knight", names)
        self.assertIn("smoke", names)
        knight = next(p for p in payload["profiles"] if p["name"] == "knight")
        self.assertEqual(knight["profile"]["generator"], "character")
        self.assertEqual(knight["profile"]["params"]["outfit"], "armor")

    def test_profile_params_valid_against_specs(self):
        for name, prof in agent.PROFILES.items():
            with self.subTest(profile=name):
                gen = prof.get("generator", "character")
                self.assertIn(gen, recipes.GENERATORS)
                recipe = recipes.normalize_recipe({
                    "generator": gen, "preset": prof.get("preset", "medium"),
                    "params": dict(prof.get("params", {})),
                })
                for key, value in prof.get("params", {}).items():
                    self.assertEqual(recipe["params"].get(key), value,
                                     f"{name}.{key}={value!r} did not survive normalization")

    def test_profile_dry_run_applies_params(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload = run_main(["--profile", "knight", "--dry-run", "--out-dir", tmp])
            self.assertEqual(code, 0)
            item = payload["results"][0]
            self.assertEqual(item["generator"], "character")
            self.assertEqual(item["preset"], "high")
            self.assertEqual(item["params"]["outfit"], "armor")
            self.assertEqual(item["params"]["beard"], "short")

    def test_cli_overrides_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload = run_main([
                "--profile", "knight", "--dry-run", "--preset", "low",
                "--set", "outfit=casual", "--out-dir", tmp,
            ])
            self.assertEqual(code, 0)
            item = payload["results"][0]
            self.assertEqual(item["preset"], "low")
            self.assertEqual(item["params"]["outfit"], "casual")

    def test_profile_count_and_unknown_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload = run_main(["--profile", "creature-batch", "--dry-run", "--out-dir", tmp])
            self.assertEqual(code, 0)
            self.assertEqual(len(payload["results"]), 6)
        code, payload = run_main(["--profile", "no-such-profile", "--dry-run"])
        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "invalid_arguments")
        self.assertIn("knight", payload["profiles"])

if __name__ == "__main__":
    unittest.main()
