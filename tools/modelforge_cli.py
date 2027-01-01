#!/usr/bin/env python3
"""ModelForge standalone headless launcher (Linux + Windows, stdlib-only).

Wraps ``tools/agent_generate.py`` with Blender discovery and an optional
checksum-verified portable-Blender download, so the headless mode works
on a bare machine without any manual Blender setup:

    modelforge --install-blender            # download official portable Blender 5.0.1 (SHA-256 verified)
    modelforge --blender-path               # print the Blender binary that would be used
    modelforge --generator character --preset medium --out-dir out/hero
    modelforge --auto-install --generator rock --preset low --out-dir out/rock

All other arguments pass through to agent_generate.py unchanged
(generation contract: JSON on stdout, diagnostics on stderr; exit codes
0 ok, 1 generation/validation failure, 2 environment missing).

Blender lookup order: $BLENDER_BIN -> `blender` on PATH -> launcher cache
(<data>/modelforge/blender/<version>/..., see --install-blender) ->
well-known install locations. In a source checkout run it as
``python3 tools/modelforge_cli.py ...``; releases freeze this file with
PyInstaller (packaging/modelforge.spec), bundling blender/ + tools/ so
the binary is self-contained apart from the Blender download cache.
"""
from __future__ import annotations

import glob
import hashlib
import os
import runpy
import shutil
import sys
import tarfile
import urllib.request
import zipfile

DEFAULT_BLENDER_VERSION = "5.0.1"
DOWNLOAD_BASE = "https://download.blender.org/release"

# agent_generate invocations that never need a Blender binary.
INFO_FLAGS = {"--help", "-h", "--list-generators", "--describe", "--doctor", "--dry-run"}

LAUNCHER_HELP = """ModelForge headless launcher

Usage:
  modelforge [launcher-options] [agent_generate options...]

Launcher options:
  --install-blender [VERSION]   Download the official portable Blender
                                (default %(ver)s), SHA-256 verified, into the
                                per-user cache. Prints the binary path.
  --blender-path                Print the Blender binary that would be used.
  --auto-install                If no Blender is found, download it first.
  --launcher-help               Show this text.

Everything else is passed through to agent_generate.py, e.g.:
  modelforge --generator character --preset medium --seed 42 --out-dir out/hero
  modelforge --list-generators
  modelforge --doctor

Exit codes: 0 ok, 1 generation/validation failure, 2 Blender missing.
""" % {"ver": DEFAULT_BLENDER_VERSION}


def _platform(platform_name=None):
    return platform_name or sys.platform


def _is_windows(platform_name=None):
    return _platform(platform_name).startswith("win")


def data_root(platform_name=None, env=None, home=None):
    """Per-user data dir for ModelForge caches (platform conventions)."""
    plat = _platform(platform_name)
    env = os.environ if env is None else env
    home = home or os.path.expanduser("~")
    if plat.startswith("win"):
        base = env.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        return os.path.join(base, "ModelForge")
    if plat == "darwin":
        return os.path.join(home, "Library", "Application Support", "ModelForge")
    base = env.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    return os.path.join(base, "modelforge")


def blender_cache_dir(platform_name=None, env=None, home=None):
    return os.path.join(data_root(platform_name, env, home), "blender")


def binary_name(platform_name=None):
    return "blender.exe" if _is_windows(platform_name) else "blender"


def _series(version):
    parts = version.split(".")
    return ".".join(parts[:2]) if len(parts) >= 2 else version


def archive_name(version, platform_name=None):
    plat = _platform(platform_name)
    if plat.startswith("win"):
        return "blender-%s-windows-x64.zip" % version
    if plat == "darwin":
        return "blender-%s-macos-arm64.dmg" % version
    return "blender-%s-linux-x64.tar.xz" % version


def download_url(version, platform_name=None):
    return "%s/Blender%s/%s" % (DOWNLOAD_BASE, _series(version), archive_name(version, platform_name))


def sha256_url(version, platform_name=None):
    return "%s/Blender%s/blender-%s.sha256" % (DOWNLOAD_BASE, _series(version), version)


def _cache_candidates(platform_name=None, env=None, home=None):
    base = blender_cache_dir(platform_name, env, home)
    name = binary_name(platform_name)
    found = glob.glob(os.path.join(base, "*", name)) + glob.glob(os.path.join(base, "*", "*", name))
    return sorted(found, reverse=True)


def _common_candidates(platform_name=None, env=None, home=None):
    plat = _platform(platform_name)
    env = os.environ if env is None else env
    home = home or os.path.expanduser("~")
    name = binary_name(platform_name)
    if plat.startswith("win"):
        patterns = []
        for var in ("ProgramFiles", "ProgramFiles(x86)"):
            if env.get(var):
                patterns.append(os.path.join(env[var], "Blender Foundation", "Blender *", name))
        local = env.get("LOCALAPPDATA")
        if local:
            patterns.append(os.path.join(local, "Programs", "Blender Foundation", "Blender *", name))
        patterns.append(os.path.join(home, "blender*", name))
    elif plat == "darwin":
        patterns = ["/Applications/Blender.app/Contents/MacOS/Blender"]
    else:
        patterns = [
            "/usr/bin/blender",
            "/usr/local/bin/blender",
            "/opt/blender*/blender",
            os.path.join(home, "blender*", "blender"),
            os.path.join(home, ".local", "bin", "blender"),
        ]
    found = []
    for pattern in patterns:
        found.extend(sorted(glob.glob(pattern), reverse=True))
    return found


def locate_blender(env=None, which=None, platform_name=None, home=None):
    """Find a Blender binary: $BLENDER_BIN -> PATH -> cache -> common spots."""
    env = os.environ if env is None else env
    which = shutil.which if which is None else which
    override = (env.get("BLENDER_BIN") or "").strip()
    if override:
        return override
    on_path = which("blender")
    if on_path:
        return on_path
    for cand in _cache_candidates(platform_name, env, home) + _common_candidates(platform_name, env, home):
        if os.path.isfile(cand):
            return cand
    return None


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download_to(url, dest, opener, log):
    written = 0
    with opener(url) as resp, open(dest, "wb") as fh:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            written += len(chunk)
            if written % (64 * 1024 * 1024) < 1024 * 1024:
                log("modelforge: downloaded %.0f MB ..." % (written / 1e6),)


def _expected_sha256(sha_text, archive):
    for line in sha_text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == archive:
            return parts[0].lower()
    return None


def install_blender(version=DEFAULT_BLENDER_VERSION, platform_name=None, env=None, home=None,
                    opener=None, log=None):
    """Download + checksum-verify + extract portable Blender into the cache.

    Returns the blender binary path. Raises RuntimeError with a clear
    message on any failure (network, checksum, layout).
    """
    plat = _platform(platform_name)
    if plat == "darwin":
        raise RuntimeError("portable install is not supported on macOS; "
                           "install Blender and set BLENDER_BIN")
    opener = opener or urllib.request.urlopen
    if log is None:
        def log(msg):
            print(msg, file=sys.stderr, flush=True)
    version_dir = os.path.join(blender_cache_dir(platform_name, env, home), version)
    name = binary_name(platform_name)
    for cand in glob.glob(os.path.join(version_dir, "**", name), recursive=True):
        if os.path.isfile(cand):
            return cand
    os.makedirs(version_dir, exist_ok=True)
    archive = archive_name(version, plat)
    url = download_url(version, plat)
    tmp = os.path.join(version_dir, archive + ".download")
    log("modelforge: downloading %s" % url)
    try:
        _download_to(url, tmp, opener, log)
    except Exception as exc:
        raise RuntimeError("download failed (%s): %s" % (url, exc)) from exc
    try:
        with opener(sha256_url(version, plat)) as resp:
            sha_text = resp.read().decode("utf-8", "replace")
    except Exception as exc:
        raise RuntimeError("could not fetch checksums: %s" % exc) from exc
    expected = _expected_sha256(sha_text, archive)
    if expected is None:
        raise RuntimeError("checksum list has no entry for %s" % archive)
    actual = _sha256_file(tmp)
    if actual != expected:
        os.remove(tmp)
        raise RuntimeError("checksum mismatch for %s (got %s, expected %s)" % (archive, actual, expected))
    log("modelforge: checksum verified; extracting ...")
    if archive.endswith(".zip"):
        with zipfile.ZipFile(tmp) as zf:
            zf.extractall(version_dir)
    else:
        with tarfile.open(tmp, "r:*") as tf:
            try:
                tf.extractall(version_dir, filter="data")
            except TypeError:  # Python < 3.11.4 lacks the filter kwarg
                tf.extractall(version_dir)
    os.remove(tmp)
    candidates = sorted(
        glob.glob(os.path.join(version_dir, "**", name), recursive=True),
        key=lambda p: (len(p), p),
    )
    if not candidates:
        raise RuntimeError("archive extracted but no %s found under %s" % (name, version_dir))
    binary = candidates[0]
    if not _is_windows(plat):
        try:
            os.chmod(binary, 0o755)
        except OSError:
            pass
    return binary


def bundle_root():
    """Repo root in source checkout; PyInstaller extraction dir when frozen."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return meipass
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_agent(argv, blender_bin, root=None):
    """Execute tools/agent_generate.py in-process with Blender wired up."""
    root = root or bundle_root()
    if blender_bin:
        os.environ["BLENDER_BIN"] = blender_bin
        bin_dir = os.path.dirname(os.path.abspath(blender_bin))
        path_now = os.environ.get("PATH", "")
        parts = path_now.split(os.pathsep) if path_now else []
        if bin_dir not in parts:
            os.environ["PATH"] = bin_dir + (os.pathsep + path_now if path_now else "")
    script = os.path.join(root, "tools", "agent_generate.py")
    sys.argv = ["agent_generate.py"] + list(argv)
    try:
        runpy.run_path(script, run_name="__main__")
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return int(exc.code) if isinstance(exc.code, int) else 1
    return 0


def _missing_hint():
    return ("modelforge: no Blender binary found. Install one with "
            "`modelforge --install-blender` (official portable build, "
            "checksum-verified), set BLENDER_BIN, or put `blender` on PATH.")


def main(argv=None, platform_name=None, env=None, home=None, opener=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if "--launcher-help" in args:
        print(LAUNCHER_HELP)
        return 0
    if "--blender-path" in args:
        found = locate_blender(env=env, platform_name=platform_name, home=home)
        if found:
            print(found)
            return 0
        print(_missing_hint(), file=sys.stderr)
        return 2
    if "--install-blender" in args:
        idx = args.index("--install-blender")
        version = DEFAULT_BLENDER_VERSION
        if idx + 1 < len(args) and not args[idx + 1].startswith("-"):
            version = args[idx + 1]
        try:
            print(install_blender(version, platform_name=platform_name, env=env, home=home, opener=opener))
        except RuntimeError as exc:
            print("modelforge: %s" % exc, file=sys.stderr)
            return 2
        return 0
    auto_install = "--auto-install" in args
    if auto_install:
        args.remove("--auto-install")
    blender_bin = locate_blender(env=env, platform_name=platform_name, home=home)
    info_only = bool(args) and any(a in INFO_FLAGS for a in args)
    if blender_bin is None and not info_only:
        if auto_install:
            try:
                blender_bin = install_blender(platform_name=platform_name, env=env, home=home, opener=opener)
            except RuntimeError as exc:
                print("modelforge: %s" % exc, file=sys.stderr)
                return 2
        else:
            print(_missing_hint(), file=sys.stderr)
            return 2
    if blender_bin is None:
        print("modelforge: warning: no Blender found (info-only command)",
              file=sys.stderr, flush=True)
    return run_agent(args, blender_bin)


def _entrypoint():
    try:
        return main()
    except BrokenPipeError:
        # Downstream `| head` closed the pipe; silence further flush
        # errors on interpreter shutdown and report failure via exit code.
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except OSError:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(_entrypoint())
