import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "..", "blender", "recipes.py")
spec = importlib.util.spec_from_file_location("pmg_recipes", PATH)
recipes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recipes)


class TestNormalizeRecipe(unittest.TestCase):
    def test_defaults_for_every_generator(self):
        for gen in recipes.GENERATORS:
            recipe = recipes.normalize_recipe({"generator": gen})
            self.assertEqual(recipe["generator"], gen)
            self.assertEqual(recipe["preset"], "medium")
            for name, spec_tuple in recipes.PARAM_SPECS[gen].items():
                self.assertIn(name, recipe["params"])
                self.assertEqual(recipe["params"][name], spec_tuple[3])

    def test_unknown_generator_falls_back(self):
        recipe = recipes.normalize_recipe({"generator": "nope"})
        self.assertEqual(recipe["generator"], "character")

    def test_values_are_clamped(self):
        recipe = recipes.normalize_recipe({
            "generator": "character",
            "params": {"height": 99.0, "muscle": -5, "hair_style": " mohawk ", "skin_tone": "red"},
        })
        self.assertEqual(recipe["params"]["height"], 2.2)
        self.assertEqual(recipe["params"]["muscle"], 0.0)
        # unknown enum and bad colour fall back to defaults
        self.assertEqual(recipe["params"]["hair_style"], "short")
        self.assertEqual(recipe["params"]["skin_tone"], "#c68863")

    def test_root_motion_bool_param(self):
        r = recipes.normalize_recipe({"generator": "character"})
        self.assertFalse(r["params"]["root_motion"])
        r = recipes.normalize_recipe({"generator": "character", "params": {"root_motion": True}})
        self.assertTrue(r["params"]["root_motion"])
        r = recipes.normalize_recipe({"generator": "creature", "params": {"root_motion": "yes"}})
        self.assertTrue(r["params"]["root_motion"])
        r = recipes.normalize_recipe({"generator": "robot", "params": {"root_motion": "banana"}})
        self.assertFalse(r["params"]["root_motion"])
        # generators without the flag don't carry it at all
        r = recipes.normalize_recipe({"generator": "car", "params": {"root_motion": True}})
        self.assertNotIn("root_motion", r["params"])

    def test_rogue_outfit_enum(self):
        r = recipes.normalize_recipe({"generator": "character", "params": {"outfit": "rogue"}})
        self.assertEqual(r["params"]["outfit"], "rogue")
        r = recipes.normalize_recipe({"generator": "character", "params": {"outfit": "pirate"}})
        self.assertEqual(r["params"]["outfit"], "casual")

    def test_creature_wings_enum(self):
        r = recipes.normalize_recipe({"generator": "creature"})
        self.assertEqual(r["params"]["wings"], "none")
        r = recipes.normalize_recipe({"generator": "creature", "params": {"wings": "large"}})
        self.assertEqual(r["params"]["wings"], "large")
        r = recipes.normalize_recipe({"generator": "creature", "params": {"wings": "huge"}})
        self.assertEqual(r["params"]["wings"], "none")
        # wings is creature-only
        self.assertNotIn("wings", recipes.PARAM_SPECS["character"])

    def test_mage_outfit_enum(self):
        r = recipes.normalize_recipe({"generator": "character", "params": {"outfit": "mage"}})
        self.assertEqual(r["params"]["outfit"], "mage")
        r = recipes.normalize_recipe({"generator": "character", "params": {"outfit": "wizard"}})
        self.assertEqual(r["params"]["outfit"], "casual")

    def test_creature_jump_clip(self):
        r = recipes.normalize_recipe({"generator": "creature", "animation": {"clip": "jump"}})
        self.assertEqual(r["animation"]["clip"], "jump")
        r = recipes.normalize_recipe({"generator": "creature", "animation": {"clip": "wave"}})
        self.assertEqual(r["animation"]["clip"], "idle")

    def test_shield_generator(self):
        self.assertIn("shield", recipes.GENERATORS)
        r = recipes.normalize_recipe({"generator": "shield"})
        self.assertEqual(r["params"]["shape"], "heater")
        self.assertEqual(r["params"]["boss"], "dome")
        self.assertEqual(r["params"]["emblem"], "cross")
        r = recipes.normalize_recipe({"generator": "shield", "params": {"shape": "round", "boss": "spike", "emblem": "stripe", "size": 99}})
        self.assertEqual(r["params"]["shape"], "round")
        self.assertEqual(r["params"]["boss"], "spike")
        self.assertEqual(r["params"]["size"], 1.0)
        r = recipes.normalize_recipe({"generator": "shield", "params": {"shape": "hex"}})
        self.assertEqual(r["params"]["shape"], "heater")

    def test_sword_blade_style(self):
        r = recipes.normalize_recipe({"generator": "sword", "params": {"blade_style": "dagger"}})
        self.assertEqual(r["params"]["blade_style"], "dagger")
        r = recipes.normalize_recipe({"generator": "sword", "params": {"blade_style": "katana"}})
        self.assertEqual(r["params"]["blade_style"], "straight")

    def test_beard_enum(self):
        r = recipes.normalize_recipe({"generator": "character"})
        self.assertEqual(r["params"]["beard"], "none")
        r = recipes.normalize_recipe({"generator": "character", "params": {"beard": "full"}})
        self.assertEqual(r["params"]["beard"], "full")
        r = recipes.normalize_recipe({"generator": "character", "params": {"beard": "goatee"}})
        self.assertEqual(r["params"]["beard"], "none")
        self.assertNotIn("beard", recipes.PARAM_SPECS["robot"])

    def test_creature_tail_style_enum(self):
        r = recipes.normalize_recipe({"generator": "creature", "params": {"tail_style": "club"}})
        self.assertEqual(r["params"]["tail_style"], "club")
        r = recipes.normalize_recipe({"generator": "creature", "params": {"tail_style": "long"}})
        self.assertEqual(r["params"]["tail_style"], "long")
        r = recipes.normalize_recipe({"generator": "creature", "params": {"tail_style": "bushy"}})
        self.assertEqual(r["params"]["tail_style"], "long")

    def test_robot_backpack_enum(self):
        r = recipes.normalize_recipe({"generator": "robot"})
        self.assertEqual(r["params"]["backpack"], "box")
        r = recipes.normalize_recipe({"generator": "robot", "params": {"backpack": "tanks"}})
        self.assertEqual(r["params"]["backpack"], "tanks")
        r = recipes.normalize_recipe({"generator": "robot", "params": {"backpack": "jetpack"}})
        self.assertEqual(r["params"]["backpack"], "box")

    def test_creature_mane_enum(self):
        r = recipes.normalize_recipe({"generator": "creature"})
        self.assertEqual(r["params"]["mane"], "none")
        r = recipes.normalize_recipe({"generator": "creature", "params": {"mane": "long"}})
        self.assertEqual(r["params"]["mane"], "long")
        r = recipes.normalize_recipe({"generator": "creature", "params": {"mane": "mohawk"}})
        self.assertEqual(r["params"]["mane"], "none")

    def test_character_glasses_enum(self):
        r = recipes.normalize_recipe({"generator": "character"})
        self.assertEqual(r["params"]["glasses"], "none")
        r = recipes.normalize_recipe({"generator": "character", "params": {"glasses": "shades"}})
        self.assertEqual(r["params"]["glasses"], "shades")
        r = recipes.normalize_recipe({"generator": "character", "params": {"glasses": "monocle"}})
        self.assertEqual(r["params"]["glasses"], "none")

    def test_car_tuning_bools(self):
        r = recipes.normalize_recipe({"generator": "car"})
        self.assertFalse(r["params"]["bullbar"])
        self.assertFalse(r["params"]["roof_box"])
        r = recipes.normalize_recipe({"generator": "car", "params": {"bullbar": True, "roof_box": True}})
        self.assertTrue(r["params"]["bullbar"])
        self.assertTrue(r["params"]["roof_box"])

    def test_draco_flag_normalized(self):
        r = recipes.normalize_recipe({"generator": "character"})
        self.assertFalse(r["draco"])
        r = recipes.normalize_recipe({"generator": "character", "draco": True})
        self.assertTrue(r["draco"])
        r = recipes.normalize_recipe({"generator": "character", "draco": "true"})
        self.assertTrue(r["draco"])
        r = recipes.normalize_recipe({"generator": "character", "draco": "banana"})
        self.assertFalse(r["draco"])

    def test_animation_clip_validated_against_generator(self):
        recipe = recipes.normalize_recipe({"generator": "car", "params": {"animation": "walk"}})
        self.assertEqual(recipe["animation"]["clip"], "idle")
        recipe = recipes.normalize_recipe({"generator": "car", "animation": {"clip": "drive", "fps": 999}})
        self.assertEqual(recipe["animation"]["clip"], "drive")
        self.assertEqual(recipe["animation"]["fps"], 60)

    def test_animation_dict_does_not_clobber_param(self):
        recipe = recipes.normalize_recipe({
            "generator": "character",
            "animation": {"clip": "wave", "fps": 30},
            "params": {"animation": "dance"},
        })
        self.assertEqual(recipe["animation"]["clip"], "dance")

    def test_slug_and_seed(self):
        recipe = recipes.normalize_recipe({"name": "My Cool Hero!!", "seed": -1})
        self.assertEqual(recipe["slug"], "my-cool-hero")
        self.assertGreaterEqual(recipe["seed"], 0)

    def test_preset_config(self):
        cfg = recipes.preset_config("ultra")
        self.assertGreater(cfg["target_tris"], recipes.preset_config("low")["target_tris"])
        self.assertEqual(recipes.preset_config("bogus"), recipes.preset_config("medium"))

    def test_nan_and_inf_values(self):
        # NaN must fall back to the default (not clamp to the range max);
        # +/-inf clamp to the nearest bound like any large finite value.
        import math
        r = recipes.normalize_recipe({"generator": "character", "params": {"height": math.nan}})
        self.assertEqual(r["params"]["height"], 1.75)
        r = recipes.normalize_recipe({"generator": "character", "params": {"height": math.inf}})
        self.assertEqual(r["params"]["height"], 2.2)
        r = recipes.normalize_recipe({"generator": "character", "params": {"height": -math.inf}})
        self.assertEqual(r["params"]["height"], 1.2)


class TestExplicitParamErrors(unittest.TestCase):
    """Strict validation for explicit CLI params (beta finding F1)."""

    def test_valid_params_pass(self):
        self.assertEqual(recipes.explicit_param_errors(
            "character", {"height": 1.9, "beard": "full", "root_motion": True}), [])
        self.assertEqual(recipes.explicit_param_errors("car", {"style": "suv"}), [])
        self.assertEqual(recipes.explicit_param_errors("character", {}), [])

    def test_unknown_parameter_reported(self):
        errs = recipes.explicit_param_errors("car", {"body_style": "suv"})
        self.assertEqual(len(errs), 1)
        self.assertIn("body_style", errs[0])
        self.assertIn("style", errs[0])  # lists the valid names

    def test_invalid_enum_reported(self):
        errs = recipes.explicit_param_errors("character", {"hair_style": "purple-spiky"})
        self.assertEqual(len(errs), 1)
        self.assertIn("hair_style", errs[0])
        # bool passed for an enum param (the mane=true scripting mistake)
        errs = recipes.explicit_param_errors("creature", {"mane": True})
        self.assertEqual(len(errs), 1)
        self.assertIn("mane", errs[0])

    def test_out_of_range_and_wrong_type_reported(self):
        self.assertTrue(recipes.explicit_param_errors("character", {"height": 99}))
        self.assertTrue(recipes.explicit_param_errors("character", {"height": "tall"}))
        self.assertTrue(recipes.explicit_param_errors("character", {"height": True}))
        import math
        self.assertTrue(recipes.explicit_param_errors("character", {"height": math.nan}))
        self.assertTrue(recipes.explicit_param_errors("character", {"height": math.inf}))

    def test_bad_color_and_bool_reported(self):
        self.assertTrue(recipes.explicit_param_errors("character", {"skin_tone": "red"}))
        self.assertTrue(recipes.explicit_param_errors("character", {"root_motion": "banana"}))
        self.assertEqual(recipes.explicit_param_errors(
            "character", {"skin_tone": "#ff8c42", "root_motion": 1}), [])

    def test_unknown_generator_reported(self):
        self.assertTrue(recipes.explicit_param_errors("nope", {"height": 1.0}))


if __name__ == "__main__":
    unittest.main()
