# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the standalone headless `modelforge` binary.

Build (from repo root, Python 3.11):
    pip install pyinstaller
    pyinstaller packaging/modelforge.spec --distpath dist --workpath build

Produces dist/modelforge (Linux) / dist/modelforge.exe (Windows): a
one-file launcher bundling tools/modelforge_cli.py plus the pure-Python
payload it drives at runtime (blender/ sources and the tools/ scripts,
laid out exactly like a source checkout under PyInstaller's _MEIPASS
extraction dir, so agent_generate.py's __file__-relative paths resolve).
Blender itself is NOT bundled; the launcher finds it or downloads the
official portable build on first use (see tools/modelforge_cli.py).
"""
import os

REPO = os.path.dirname(SPECPATH)

datas = [
    (os.path.join(REPO, "blender"), "blender"),
    (os.path.join(REPO, "tools", "agent_generate.py"), "tools"),
    (os.path.join(REPO, "tools", "render_preview.py"), "tools"),
    (os.path.join(REPO, "tools", "validate_glb.py"), "tools"),
    (os.path.join(REPO, "tools", "publish_model.py"), "tools"),
]

a = Analysis(
    [os.path.join(REPO, "tools", "modelforge_cli.py")],
    pathex=[REPO],
    binaries=[],
    datas=datas,
    # agent_generate.py / validate_glb.py / publish_model.py / recipes.py
    # are data files executed at runtime (runpy / _load_module), invisible
    # to static analysis — their stdlib imports must be declared or the
    # frozen binary dies with ModuleNotFoundError (seen in CI: no 'json').
    hiddenimports=[
        "json", "argparse", "random", "time", "struct", "datetime",
        "copy", "secrets",
        "lzma", "zlib",  # tarfile xz decompression for --install-blender
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="modelforge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
