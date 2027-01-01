import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "..", "tools", "publish_model.py")
spec = importlib.util.spec_from_file_location("pmg_publish_model", PATH)
publish_model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish_model)


class TestPublishModel(unittest.TestCase):
    def _setup_dirs(self, tmp):
        input_dir = os.path.join(tmp, "out")
        repo = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(repo, "docs", "models"))
        os.makedirs(input_dir)
        with open(os.path.join(repo, "docs", "models", "index.json"), "w") as fh:
            json.dump([], fh)
        with open(os.path.join(input_dir, "hero.glb"), "wb") as fh:
            fh.write(b"glTF" + b"\x00" * 100)
        meta = {
            "name": "Hero", "slug": "hero", "generator": "character",
            "preset": "medium", "seed": 3,
            "output": {"triangles": 1234, "target_triangles": 60000,
                       "bones": ["hips"], "animations": ["idle"], "duration_seconds": 4.0,
                       "expression": "smile"},
        }
        with open(os.path.join(input_dir, "hero.meta.json"), "w") as fh:
            json.dump(meta, fh)
        return input_dir, repo

    def test_publish_creates_entry_and_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_dir, repo = self._setup_dirs(tmp)
            entry = publish_model.publish(input_dir, repo, created_at="2026-01-01T00:00:00Z")
            self.assertTrue(entry["id"].startswith("hero-"))
            dest = os.path.join(repo, "docs", "models", entry["id"], "model.glb")
            self.assertTrue(os.path.exists(dest))
            with open(os.path.join(repo, "docs", "models", "index.json")) as fh:
                index = json.load(fh)
            self.assertEqual(len(index), 1)
            self.assertEqual(index[0]["triangles"], 1234)
            self.assertEqual(index[0]["expression"], "smile")
            self.assertEqual(index[0]["created_at"], "2026-01-01T00:00:00Z")

    def test_thumbnail_copied_and_indexed(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_dir, repo = self._setup_dirs(tmp)
            with open(os.path.join(input_dir, "thumbnail.jpg"), "wb") as fh:
                fh.write(b"\xff\xd8\xff" + b"\x00" * 50)
            entry = publish_model.publish(input_dir, repo)
            self.assertEqual(entry["thumbnail"], f"models/{entry['id']}/thumbnail.jpg")
            dest = os.path.join(repo, "docs", "models", entry["id"], "thumbnail.jpg")
            self.assertTrue(os.path.exists(dest))

    def test_without_thumbnail_entry_is_null(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_dir, repo = self._setup_dirs(tmp)
            entry = publish_model.publish(input_dir, repo)
            self.assertIsNone(entry["thumbnail"])

    def test_republish_same_model_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_dir, repo = self._setup_dirs(tmp)
            publish_model.publish(input_dir, repo)
            publish_model.publish(input_dir, repo)
            with open(os.path.join(repo, "docs", "models", "index.json")) as fh:
                index = json.load(fh)
            self.assertEqual(len(index), 1)


if __name__ == "__main__":
    unittest.main()
