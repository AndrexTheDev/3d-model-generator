#!/usr/bin/env bash
# Install MPFB2 (pinned) into a real Blender binary as an extension.
#
# Why this is a separate script: MPFB2 (>= 0.9) ships as a Blender
# *extension* (blender_manifest.toml) and refuses to load as a legacy
# addon ("package does not name an extension"). The pip `bpy` module has
# no extension operators at all, so this only works with the official
# Blender binary — i.e. in GitHub Actions (see .github/workflows/photoreal.yml)
# or a local Blender install.
#
# Approach (hardened after the first CI run): package the extension by
# hand (deterministic zip layout), install+enable via the Python
# operator with preferences saved, then probe in a fresh Blender process
# launched the same way the build step launches it (user preferences
# loaded, so the enabled extension is imported at startup). Failures
# print the captured log tail as a GitHub Actions ::error:: annotation.
#
# Usage:  BLENDER_BIN=/path/to/blender bash tools/setup_mpfb.sh
# Optional env:
#   MPFB2_REF   git ref to fetch (default: pinned commit below)
#   MPFB_WORK   scratch dir (default: .build/mpfb)
set -euo pipefail

BLENDER_BIN="${BLENDER_BIN:?Set BLENDER_BIN to the blender executable}"
# Absolutize: the script cd's into the scratch dir, which would break a
# relative BLENDER_BIN such as ".build/blender/blender" (exit 127).
BLENDER_BIN="$(cd "$(dirname "$BLENDER_BIN")" && pwd)/$(basename "$BLENDER_BIN")"
test -x "$BLENDER_BIN"
MPFB2_REF="${MPFB2_REF:-894957c40086d0751655c05fd75554014d186503}"
MPFB_WORK="${MPFB_WORK:-.build/mpfb}"
REPO="https://github.com/makehumancommunity/mpfb2"

mkdir -p "$MPFB_WORK"
cd "$MPFB_WORK"
WORK_ABS="$PWD"

fail_with() {  # $1 = label, $2 = log file
  local msg
  msg=$(tail -c 1200 "$2" | awk '{gsub(/%/, "%25"); printf "%s%%0A", $0}')
  echo "::error::${1} failed. Log tail: ${msg}"
  exit 1
}

if [ ! -d mpfb2 ]; then
  echo "Downloading MPFB2 @ ${MPFB2_REF} ..."
  curl -fsSL --retry 3 -o mpfb2.zip "${REPO}/archive/${MPFB2_REF}.zip"
  rm -rf mpfb2-src && mkdir mpfb2-src
  python3 -c "import zipfile; zipfile.ZipFile('mpfb2.zip').extractall('mpfb2-src')"
  mv mpfb2-src/mpfb2-* mpfb2
  rm -rf mpfb2-src mpfb2.zip
fi

# Package manually: extension contents at zip root (blender_manifest.toml
# at the top), which is the layout the installer expects. The
# `blender --command extension build` CLI form varies across versions,
# so we do not rely on it.
EXT_ZIP="$WORK_ABS/mpfb-extension.zip"
rm -f "$EXT_ZIP"
MPFB_ZIP="$EXT_ZIP" python3 - <<'PYEOF'
import os, pathlib, zipfile
src = pathlib.Path("mpfb2/src/mpfb")
with zipfile.ZipFile(os.environ["MPFB_ZIP"], "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(src.rglob("*")):
        if p.is_file():
            z.write(p, p.relative_to(src).as_posix())
print("extension zip written")
PYEOF
test -s "$EXT_ZIP"

# Install + enable via the Python operator; save preferences so later
# Blender invocations in this job load the extension at startup.
# (No --factory-startup: that would discard the enabled state.)
EXT_ZIP="$EXT_ZIP" "$BLENDER_BIN" -b --python-exit-code 1 --python-expr "
import bpy, os
fp = os.environ['EXT_ZIP']
try:
    bpy.ops.extensions.package_install_files(filepath=fp, repo='user_default', enable_on_install=True, overwrite=True)
except Exception:
    bpy.ops.extensions.package_install_files(filepath=fp, enable_on_install=True, overwrite=True)
bpy.ops.wm.save_userpref()
print('MPFB_INSTALL_OK')
" > install.log 2>&1 || fail_with "MPFB2 install" install.log
grep -q MPFB_INSTALL_OK install.log || fail_with "MPFB2 install (marker missing)" install.log

# Probe in a fresh process launched like the build step (user preferences
# loaded -> enabled extension imported at startup). The build script
# relies on this via its dynamic_import() suffix search.
"$BLENDER_BIN" -b --python-exit-code 1 --python-expr "
import importlib, sys
found = None
for name in list(sys.modules):
    if name.endswith('mpfb.services.humanservice'):
        found = importlib.import_module(name)
        break
assert found is not None and hasattr(found, 'HumanService'), 'MPFB2 HumanService not importable'
print('MPFB_PROBE_OK', found.__name__)
" > probe.log 2>&1 || fail_with "MPFB2 probe" probe.log
grep -q MPFB_PROBE_OK probe.log || fail_with "MPFB2 probe (marker missing)" probe.log

echo "setup_mpfb: MPFB2 installed into $BLENDER_BIN"
