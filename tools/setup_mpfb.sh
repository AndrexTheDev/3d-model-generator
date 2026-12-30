#!/usr/bin/env bash
# Install MPFB2 (pinned) into a real Blender binary as an extension.
#
# Why this is a separate script: MPFB2 (>= 0.9) ships as a Blender
# *extension* (blender_manifest.toml) and refuses to load as a legacy
# addon ("package does not name an extension"). The pip `bpy` module has
# no extension operators at all, so this only works with the official
# Blender binary — i.e. in GitHub Actions (see .github/workflows/photoreal.yml)
# or a local Blender install. It is NOT verified by our local test suite;
# failures are loud (set -euo pipefail + a probe import at the end).
#
# Usage:  BLENDER_BIN=/path/to/blender bash tools/setup_mpfb.sh
# Optional env:
#   MPFB2_REF   git ref to fetch (default: pinned commit below)
#   MPFB_WORK   scratch dir (default: .build/mpfb)
set -euo pipefail

BLENDER_BIN="${BLENDER_BIN:?Set BLENDER_BIN to the blender executable}"
MPFB2_REF="${MPFB2_REF:-894957c40086d0751655c05fd75554014d186503}"
MPFB_WORK="${MPFB_WORK:-.build/mpfb}"
REPO="https://github.com/makehumancommunity/mpfb2"

mkdir -p "$MPFB_WORK"
cd "$MPFB_WORK"

if [ ! -d mpfb2 ]; then
  echo "Downloading MPFB2 @ ${MPFB2_REF} ..."
  curl -fsSL --retry 3 -o mpfb2.zip "${REPO}/archive/${MPFB2_REF}.zip"
  rm -rf mpfb2-src && mkdir mpfb2-src
  python3 -c "import zipfile; zipfile.ZipFile('mpfb2.zip').extractall('mpfb2-src')"
  mv mpfb2-src/mpfb2-* mpfb2
  rm -rf mpfb2-src mpfb2.zip
fi

# Build the extension package with Blender's own tooling. The CLI form has
# varied between Blender versions, so try the documented invocation first
# and fall back to zipping the extension dir by hand (contents at zip root,
# which is the layout `extension install` expects).
EXT_ZIP="mpfb-extension.zip"
rm -f "$EXT_ZIP"
if ! (cd mpfb2/src/mpfb && "$BLENDER_BIN" --command extension build --output-file "$OLDPWD/$EXT_ZIP" 2>/dev/null) \
   || [ ! -s "$EXT_ZIP" ]; then
  echo "blender extension build unavailable in this form; packaging manually ..."
  (cd mpfb2/src/mpfb && python3 -c "
import zipfile, pathlib
with zipfile.ZipFile('$OLDPWD/$EXT_ZIP', 'w', zipfile.ZIP_DEFLATED) as z:
    for p in pathlib.Path('.').rglob('*'):
        if p.is_file():
            z.write(p, p.as_posix())
")
fi
test -s "$EXT_ZIP"

# Install + enable. `extension install` form also varies; try both the
# --command form and a plain install-files run, then probe.
if ! "$BLENDER_BIN" --command extension install --filepath "$PWD/$EXT_ZIP" --enable 2>/dev/null; then
  "$BLENDER_BIN" -b --factory-startup --python-expr "
import bpy
bpy.ops.extension.package_install_files(filepath='$PWD/$EXT_ZIP', enable=True)
" || true
fi

# Probe: the dynamic-import quirk from MPFB's script_samples must resolve.
"$BLENDER_BIN" -b --factory-startup --python-expr "
import importlib, sys
found = None
for name in list(sys.modules):
    if name.endswith('mpfb.services.humanservice'):
        found = importlib.import_module(name)
        break
assert found is not None and hasattr(found, 'HumanService'), 'MPFB2 HumanService not importable'
print('MPFB_PROBE_OK', found.__name__)
"
echo "setup_mpfb: MPFB2 installed into $BLENDER_BIN"
