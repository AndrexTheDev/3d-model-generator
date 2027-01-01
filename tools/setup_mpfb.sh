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

# --- System assets pack (official CC0 zip, ~267 MB) ----------------------- #
# Hair/eyes/clothes/skins live in the MakeHuman system-assets pack, which
# MPFB installs into its user-data directory (LocationService user data).
# We use MPFB's own installer (AssetService.install_asset_pack_zip) and
# probe the result, so a bad download/layout fails loudly here instead of
# silently producing a nude mannequin in the build step.
# Optional env:
#   MPFB_SYSTEM_ASSETS_ZIP   use this local zip instead of downloading
#   MPFB_SKIP_SYSTEM_ASSETS=1  skip entirely (build will warn per asset)
ASSETS_MIRROR1="https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip"
ASSETS_MIRROR2="https://files1.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip"
ASSETS_DIR="$(cd "$WORK_ABS/.." && pwd)/system-assets"
ASSETS_ZIP="$ASSETS_DIR/makehuman_system_assets_cc0.zip"
ASSETS_ZIP_ABS=""
mkdir -p "$ASSETS_DIR"

if [ "${MPFB_SKIP_SYSTEM_ASSETS:-0}" = "1" ]; then
  echo "::warning::MPFB_SKIP_SYSTEM_ASSETS=1 - skipping system assets (hair/clothes/eyes unavailable)"
elif [ -n "${MPFB_SYSTEM_ASSETS_ZIP:-}" ]; then
  ASSETS_ZIP_ABS="$(cd "$(dirname "$MPFB_SYSTEM_ASSETS_ZIP")" && pwd)/$(basename "$MPFB_SYSTEM_ASSETS_ZIP")"
  if [ ! -f "$ASSETS_ZIP_ABS" ]; then
    echo "::error::MPFB_SYSTEM_ASSETS_ZIP not found: $ASSETS_ZIP_ABS"
    exit 1
  fi
  echo "Using local system assets zip: $ASSETS_ZIP_ABS"
elif [ -s "$ASSETS_ZIP" ]; then
  ASSETS_ZIP_ABS="$ASSETS_ZIP"
  echo "Using cached system assets zip: $ASSETS_ZIP_ABS"
else
  echo "Downloading MakeHuman system assets (CC0, ~267 MB) ..."
  if curl -fsSL --retry 3 --connect-timeout 30 -o "$ASSETS_ZIP.tmp" "$ASSETS_MIRROR1"; then
    mv "$ASSETS_ZIP.tmp" "$ASSETS_ZIP"
  else
    echo "::warning::system assets mirror1 failed, trying mirror2 ..."
    if ! curl -fsSL --retry 3 --connect-timeout 30 -o "$ASSETS_ZIP.tmp" "$ASSETS_MIRROR2"; then
      echo "::error::MakeHuman system assets download failed (both mirrors)"
      exit 1
    fi
    mv "$ASSETS_ZIP.tmp" "$ASSETS_ZIP"
  fi
  ASSETS_ZIP_ABS="$ASSETS_ZIP"
  ls -lh "$ASSETS_ZIP_ABS"
fi

if [ "${MPFB_SKIP_SYSTEM_ASSETS:-0}" != "1" ]; then
  ASSETS_ZIP_ABS="$ASSETS_ZIP_ABS" "$BLENDER_BIN" -b --python-exit-code 1 --python-expr "
import bpy, os, importlib, sys
zip_path = os.environ['ASSETS_ZIP_ABS']
try:
    bpy.ops.preferences.addon_enable(module='bl_ext.user_default.mpfb')
except Exception:
    pass
mod = None
for name in list(sys.modules):
    if name.endswith('mpfb.services.assetservice'):
        mod = importlib.import_module(name)
        break
if mod is None:
    mod = importlib.import_module('bl_ext.user_default.mpfb.services.assetservice')
AssetService = mod.AssetService
loc = importlib.import_module(mod.__name__.rsplit('.', 1)[0] + '.locationservice')
LocationService = loc.LocationService
target = LocationService.get_user_data()
ok, err, fixed, details = AssetService.install_asset_pack_zip(zip_path, target, 'INSTALL')
print('ASSETS_INSTALL', ok, err, fixed, details)
print('ASSETS_TARGET', target)
installed, modern = AssetService.check_if_modern_makehuman_system_assets_installed()
print('ASSETS_PACK_CHECK', installed, modern)
for frag, sub in [('low-poly.mhclo', 'eyes'), ('short01.mhclo', 'hair'),
                  ('female_casualsuit01.mhclo', 'clothes'),
                  ('young_caucasian_female.mhmat', 'skins')]:
    print('ASSET_PROBE', frag, AssetService.find_asset_absolute_path(frag, asset_subdir=sub))
print('ASSETS_INSTALL_OK')
" > assets.log 2>&1 || fail_with "system assets install" assets.log
  grep -q ASSETS_INSTALL_OK assets.log || fail_with "system assets install (marker missing)" assets.log
  grep -E "ASSETS_INSTALL |ASSETS_PACK_CHECK|ASSET_PROBE" assets.log || true
  echo "setup_mpfb: system assets installed"
fi

# --- FaceUnits01 pack (ARKit facial morphs, optional) --------------------- #
# 52 facial shape-key targets used when a recipe sets arkit_faceunits.
# Optional: every failure here only warns (the builder falls back to the
# classic expression units that ship with the extension).
# Optional env:
#   MPFB_FACEUNITS_ZIP     use this local zip instead of downloading
#   MPFB_SKIP_FACEUNITS=1  skip entirely
FACEUNITS_URLS=(
  "https://files.makehumancommunity.org/functional/faceunits01.zip"
  "https://files1.makehumancommunity.org/functional/faceunits01.zip"
)
# Verified archive SHA-256 (official pack page, 0.2 MB functional pack).
FACEUNITS_SHA256="d113107bd7eb59f3af4df6fc0ec29bfcc593f496d0b336aec14f086a80ce7146"
FACEUNITS_DIR="$(cd "$WORK_ABS/.." && pwd)/faceunits01"
FACEUNITS_ZIP="$FACEUNITS_DIR/faceunits01.zip"
FACEUNITS_ZIP_ABS=""
mkdir -p "$FACEUNITS_DIR"

if [ "${MPFB_SKIP_FACEUNITS:-0}" = "1" ]; then
  echo "::warning::MPFB_SKIP_FACEUNITS=1 - skipping faceunits01 pack (arkit_faceunits unavailable)"
elif [ -n "${MPFB_FACEUNITS_ZIP:-}" ]; then
  FACEUNITS_ZIP_ABS="$(cd "$(dirname "$MPFB_FACEUNITS_ZIP")" && pwd)/$(basename "$MPFB_FACEUNITS_ZIP")"
  if [ ! -f "$FACEUNITS_ZIP_ABS" ]; then
    echo "::warning::MPFB_FACEUNITS_ZIP not found: $FACEUNITS_ZIP_ABS (continuing without faceunits01)"
    FACEUNITS_ZIP_ABS=""
  else
    echo "Using local faceunits01 zip: $FACEUNITS_ZIP_ABS"
  fi
elif [ -s "$FACEUNITS_ZIP" ]; then
  FACEUNITS_ZIP_ABS="$FACEUNITS_ZIP"
  echo "Using cached faceunits01 zip: $FACEUNITS_ZIP_ABS"
else
  for url in "${FACEUNITS_URLS[@]}"; do
    echo "Trying faceunits01 download: $url"
    if curl -fsSL --retry 2 --connect-timeout 30 -o "$FACEUNITS_ZIP.tmp" "$url"; then
      GOT_SHA="$(sha256sum "$FACEUNITS_ZIP.tmp" | cut -d' ' -f1)"
      if [ "$GOT_SHA" != "$FACEUNITS_SHA256" ]; then
        echo "::warning::faceunits01 checksum mismatch from $url (got $GOT_SHA)"
        rm -f "$FACEUNITS_ZIP.tmp"
        continue
      fi
      mv "$FACEUNITS_ZIP.tmp" "$FACEUNITS_ZIP"
      FACEUNITS_ZIP_ABS="$FACEUNITS_ZIP"
      echo "faceunits01 downloaded from $url (sha256 verified)"
      break
    fi
    echo "::warning::faceunits01 download failed: $url"
  done
  if [ -n "$FACEUNITS_ZIP_ABS" ]; then
    ls -lh "$FACEUNITS_ZIP_ABS"
  else
    echo "::warning::faceunits01 pack unavailable (all URLs failed); arkit_faceunits will fall back to classic units"
  fi
fi

if [ -n "$FACEUNITS_ZIP_ABS" ]; then
  FACEUNITS_ZIP_ABS="$FACEUNITS_ZIP_ABS" "$BLENDER_BIN" -b --python-exit-code 1 --python-expr "
import bpy, os, importlib, sys
zip_path = os.environ['FACEUNITS_ZIP_ABS']
try:
    bpy.ops.preferences.addon_enable(module='bl_ext.user_default.mpfb')
except Exception:
    pass
mod = None
for name in list(sys.modules):
    if name.endswith('mpfb.services.assetservice'):
        mod = importlib.import_module(name)
        break
if mod is None:
    mod = importlib.import_module('bl_ext.user_default.mpfb.services.assetservice')
AssetService = mod.AssetService
loc = importlib.import_module(mod.__name__.rsplit('.', 1)[0] + '.locationservice')
LocationService = loc.LocationService
target = LocationService.get_user_data()
ok, err, fixed, details = AssetService.install_asset_pack_zip(zip_path, target, 'INSTALL')
print('FACEUNITS_INSTALL', ok, err, fixed, details)
ts = importlib.import_module(mod.__name__.rsplit('.', 1)[0] + '.targetservice')
print('FACEUNITS_PROBE cheekPuff:', ts.TargetService.target_full_path('cheekPuff'))
print('FACEUNITS_INSTALL_OK')
" > faceunits.log 2>&1
  if grep -q FACEUNITS_INSTALL_OK faceunits.log; then
    grep -E "FACEUNITS_INSTALL |FACEUNITS_PROBE" faceunits.log || true
    echo "setup_mpfb: faceunits01 install attempted"
  else
    echo "::warning::faceunits01 install failed (continuing without it)"
    tail -5 faceunits.log || true
  fi
fi

# --- Viseme packs (official functional zips) -------------------------------- #
# visemes01 = Microsoft-style phoneme visemes (22 channels), visemes02 =
# Meta/Oculus-style (15). They feed the talk clip's animated mouth
# (recipe param visemes; see _morph_values in mpfb_build_human.py).
# Optional: without them the talk clip falls back to ARKit jaw/box keys,
# then to no mouth animation. Optional env:
#   MPFB_VISEMES01_ZIP / MPFB_VISEMES02_ZIP   local zip instead of download
#   MPFB_SKIP_VISEMES01=1 / MPFB_SKIP_VISEMES02=1   skip entirely
install_viseme_pack() {
  local pack="$1" probe="$2"
  local pack_upper zip_var skip_var zip_val skip_val url
  pack_upper="$(echo "$pack" | tr '[:lower:]' '[:upper:]')"
  zip_var="MPFB_${pack_upper}_ZIP"
  skip_var="MPFB_SKIP_${pack_upper}"
  zip_val="${!zip_var:-}"
  skip_val="${!skip_var:-}"
  local urls=(
    "https://files.makehumancommunity.org/functional/$pack.zip"
    "https://files1.makehumancommunity.org/functional/$pack.zip"
  )
  local pack_dir zip_path zip_abs=""
  pack_dir="$(cd "$WORK_ABS/.." && pwd)/$pack"
  zip_path="$pack_dir/$pack.zip"
  mkdir -p "$pack_dir"

  if [ "$skip_val" = "1" ]; then
    echo "::warning::$skip_var=1 - skipping $pack (visemes unavailable)"
    return 0
  elif [ -n "$zip_val" ]; then
    zip_abs="$(cd "$(dirname "$zip_val")" && pwd)/$(basename "$zip_val")"
    if [ ! -f "$zip_abs" ]; then
      echo "::warning::$zip_var not found: $zip_abs (continuing without $pack)"
      return 0
    fi
    echo "Using local $pack zip: $zip_abs"
  elif [ -s "$zip_path" ]; then
    zip_abs="$zip_path"
    echo "Using cached $pack zip: $zip_abs"
  else
    for url in "${urls[@]}"; do
      echo "Trying $pack download: $url"
      if curl -fsSL --retry 2 --connect-timeout 30 -o "$zip_path.tmp" "$url"; then
        mv "$zip_path.tmp" "$zip_path"
        zip_abs="$zip_path"
        echo "$pack downloaded from $url"
        break
      fi
      echo "::warning::$pack download failed: $url"
    done
    if [ -z "$zip_abs" ]; then
      echo "::warning::$pack pack unavailable (all URLs failed); talk-clip mouth animation will use fallback keys"
      return 0
    fi
  fi

  VISEME_ZIP_ABS="$zip_abs" VISEME_PROBE="$probe" VISEME_PACK="$pack" "$BLENDER_BIN" -b --python-exit-code 1 --python-expr "
import bpy, os, importlib, sys
zip_path = os.environ['VISEME_ZIP_ABS']
probe = os.environ['VISEME_PROBE']
pack = os.environ['VISEME_PACK']
try:
    bpy.ops.preferences.addon_enable(module='bl_ext.user_default.mpfb')
except Exception:
    pass
mod = None
for name in list(sys.modules):
    if name.endswith('mpfb.services.assetservice'):
        mod = importlib.import_module(name)
        break
if mod is None:
    mod = importlib.import_module('bl_ext.user_default.mpfb.services.assetservice')
AssetService = mod.AssetService
loc = importlib.import_module(mod.__name__.rsplit('.', 1)[0] + '.locationservice')
LocationService = loc.LocationService
target = LocationService.get_user_data()
ok, err, fixed, details = AssetService.install_asset_pack_zip(zip_path, target, 'INSTALL')
print(pack.upper() + '_INSTALL', ok, err, fixed, details)
ts = importlib.import_module(mod.__name__.rsplit('.', 1)[0] + '.targetservice')
found = ts.TargetService.target_full_path(probe)
print(pack.upper() + '_PROBE ' + probe + ':', found)
if ok and found is not None:
    print('VISEME_INSTALL_OK')
" > "$pack_dir/install.log" 2>&1 || true
  if grep -q VISEME_INSTALL_OK "$pack_dir/install.log"; then
    grep -E "_INSTALL |_PROBE " "$pack_dir/install.log" | sed "s/^/$pack: /" || true
    echo "setup_mpfb: $pack install attempted"
  else
    echo "::warning::$pack install failed (continuing without it)"
    tail -5 "$pack_dir/install.log" || true
  fi
}

install_viseme_pack visemes01 aa_ah_ax_01
install_viseme_pack visemes02 aa

echo "setup_mpfb: MPFB2 installed into $BLENDER_BIN"
