"""Tests for tools/modelforge_cli.py (standalone headless launcher).

Offline-only: Blender discovery order, per-platform cache paths, and the
checksum-verified install logic against an in-memory fake archive.
"""
import hashlib
import importlib.util
import io
import os
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_cli():
    path = os.path.join(ROOT, "tools", "modelforge_cli.py")
    spec = importlib.util.spec_from_file_location("modelforge_cli", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cli = _load_cli()


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fake_tarxz(binary_body=b"fake-blender-binary"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as tf:
        info = tarfile.TarInfo("blender-9.9.9-linux-x64/blender")
        info.size = len(binary_body)
        info.mode = 0o755
        tf.addfile(info, io.BytesIO(binary_body))
    return buf.getvalue()


class LocateBlenderTests(unittest.TestCase):
    def test_env_override_wins(self):
        found = cli.locate_blender(env={"BLENDER_BIN": "/opt/custom/blender"},
                                   which=lambda _name: None, platform_name="linux")
        self.assertEqual(found, "/opt/custom/blender")

    def test_which_fallback(self):
        found = cli.locate_blender(env={}, which=lambda name: "/usr/bin/blender",
                                   platform_name="linux")
        self.assertEqual(found, "/usr/bin/blender")

    def test_cache_found_when_nothing_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = os.path.join(tmp, "modelforge", "blender", "5.0.1",
                                 "blender-5.0.1-linux-x64")
            os.makedirs(cache)
            binary = os.path.join(cache, "blender")
            with open(binary, "w", encoding="utf-8") as fh:
                fh.write("x")
            found = cli.locate_blender(env={"XDG_DATA_HOME": tmp},
                                       which=lambda _name: None, platform_name="linux")
            self.assertEqual(found, binary)


class PathLayoutTests(unittest.TestCase):
    def test_linux_data_dir_xdg(self):
        self.assertEqual(cli.data_root("linux", {"XDG_DATA_HOME": "/xdg"}, "/home/t"),
                         "/xdg/modelforge")
        self.assertEqual(cli.data_root("linux", {}, "/home/t"),
                         "/home/t/.local/share/modelforge")

    def test_windows_data_dir(self):
        root = cli.data_root("win32", {"LOCALAPPDATA": "C:/Users/T/AppData/Local"}, "C:/Users/T")
        self.assertTrue(root.replace("\\", "/").endswith("AppData/Local/ModelForge"))

    def test_archive_names_and_urls(self):
        self.assertEqual(cli.archive_name("5.0.1", "linux"), "blender-5.0.1-linux-x64.tar.xz")
        self.assertEqual(cli.archive_name("5.0.1", "win32"), "blender-5.0.1-windows-x64.zip")
        self.assertIn("/release/Blender5.0/blender-5.0.1-linux-x64.tar.xz",
                      cli.download_url("5.0.1", "linux"))
        self.assertTrue(cli.sha256_url("5.0.1", "linux").endswith("/Blender5.0/blender-5.0.1.sha256"))


class InstallBlenderTests(unittest.TestCase):
    def _opener(self, payload, sha_text):
        def opener(url):
            if url.endswith(".sha256"):
                return _Resp(sha_text.encode())
            return _Resp(payload)
        return opener

    def test_install_happy_path(self):
        payload = _fake_tarxz()
        digest = hashlib.sha256(payload).hexdigest()
        sha_text = "%s  blender-9.9.9-linux-x64.tar.xz\n" % digest
        with tempfile.TemporaryDirectory() as tmp:
            binary = cli.install_blender("9.9.9", platform_name="linux",
                                         env={"XDG_DATA_HOME": tmp}, home=tmp,
                                         opener=self._opener(payload, sha_text),
                                         log=lambda *a: None)
            self.assertTrue(os.path.isfile(binary))
            with open(binary, "rb") as fh:
                self.assertEqual(fh.read(), b"fake-blender-binary")
            # temp archive cleaned up on success
            self.assertEqual(os.listdir(os.path.dirname(binary)), ["blender"])
            # second install is a cache hit (no network needed)
            again = cli.install_blender("9.9.9", platform_name="linux",
                                        env={"XDG_DATA_HOME": tmp}, home=tmp,
                                        opener=self._opener(payload, sha_text),
                                        log=lambda *a: None)
            self.assertEqual(again, binary)

    def test_install_checksum_mismatch(self):
        payload = _fake_tarxz()
        sha_text = "%s  blender-9.9.9-linux-x64.tar.xz\n" % ("0" * 64)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                cli.install_blender("9.9.9", platform_name="linux",
                                    env={"XDG_DATA_HOME": tmp}, home=tmp,
                                    opener=self._opener(payload, sha_text),
                                    log=lambda *a: None)
            leftovers = []
            for dirpath, _dirs, files in os.walk(tmp):
                leftovers.extend(files)
            self.assertEqual(leftovers, [])


class MainTests(unittest.TestCase):
    def test_launcher_help(self):
        with mock.patch("builtins.print") as mocked:
            self.assertEqual(cli.main(["--launcher-help"]), 0)
        self.assertIn("--install-blender", "".join(str(c) for c in mocked.call_args_list))

    def test_missing_blender_blocks_generation(self):
        with mock.patch.object(cli, "locate_blender", return_value=None):
            self.assertEqual(cli.main(["--generator", "rock", "--preset", "low"]), 2)

    def test_entrypoint_broken_pipe(self):
        def boom():
            raise BrokenPipeError("downstream closed")
        with mock.patch.object(cli, "main", boom):
            self.assertEqual(cli._entrypoint(), 1)

    def test_blender_path_missing(self):
        with mock.patch.object(cli, "locate_blender", return_value=None):
            self.assertEqual(cli.main(["--blender-path"]), 2)


if __name__ == "__main__":
    unittest.main()
