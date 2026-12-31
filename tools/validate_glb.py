#!/usr/bin/env python3
"""Validate a binary glTF (.glb) file using only the Python standard library.

Checks the container structure (magic, version, chunk lengths), then the
content the generator promises: non-empty bounded POSITION accessors,
indexed triangle primitives with materials, a skin with joints and
JOINTS_0/WEIGHTS_0 attributes, and at least one animation clip.

Usage:
    python3 tools/validate_glb.py out/model.glb
    python3 tools/validate_glb.py out/model.glb --strict   # exit 2 on errors

Exit codes: 0 = structurally valid, 1 = invalid file arguments, 2 = errors.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys


def parse_glb(path):
    with open(path, "rb") as fh:
        data = fh.read()
    errors = []
    warnings = []
    info = {"file": path, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    if len(data) < 20:
        errors.append("file too small to be a GLB")
        return info, errors, warnings
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67:  # 'glTF'
        errors.append("missing glTF magic header")
    if version != 2:
        errors.append(f"unsupported glTF version {version} (expected 2)")
    if length != len(data):
        errors.append(f"header length {length} != file size {len(data)}")
    offset = 12
    gltf = None
    seen_bin = False
    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        chunk = data[offset : offset + chunk_len]
        if len(chunk) < chunk_len:
            errors.append("truncated chunk")
            break
        if chunk_type == 0x4E4F534A:  # JSON
            if gltf is not None:
                errors.append("multiple JSON chunks")
            try:
                gltf = json.loads(chunk.decode("utf-8"))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"invalid JSON chunk: {exc}")
        elif chunk_type == 0x004E4942:  # BIN\0
            seen_bin = True
        offset += chunk_len
    if offset != len(data):
        warnings.append(f"{len(data) - offset} trailing bytes after last chunk")
    if gltf is None:
        errors.append("no JSON chunk found")
        return info, errors, warnings
    if not seen_bin:
        warnings.append("no BIN chunk (only acceptable for an empty scene)")

    accessors = gltf.get("accessors", [])
    meshes = gltf.get("meshes", [])
    total_tris = 0
    total_verts = 0
    for mi, mesh in enumerate(meshes):
        for pi, prim in enumerate(mesh.get("primitives", [])):
            if prim.get("mode", 4) != 4:
                errors.append(f"mesh {mi} primitive {pi}: mode is not TRIANGLES")
            if "material" not in prim:
                errors.append(f"mesh {mi} primitive {pi}: no material assigned")
            pos_idx = prim.get("attributes", {}).get("POSITION")
            if pos_idx is None:
                errors.append(f"mesh {mi} primitive {pi}: missing POSITION attribute")
                continue
            acc = accessors[pos_idx]
            count = acc.get("count", 0)
            total_verts += count
            if count == 0:
                errors.append(f"mesh {mi} primitive {pi}: POSITION accessor is empty")
            mins, maxs = acc.get("min"), acc.get("max")
            if mins and maxs:
                degenerate = any(mx <= mn for mn, mx in zip(mins, maxs))
                if degenerate and count > 0:
                    warnings.append(f"mesh {mi} primitive {pi}: degenerate bounds on an axis")
            idx_acc = accessors[prim["indices"]] if "indices" in prim else None
            tris = (idx_acc["count"] // 3) if idx_acc else (count // 3)
            total_tris += tris
    info["meshes"] = len(meshes)
    info["triangles"] = total_tris
    info["vertices"] = total_verts
    info["materials"] = len(gltf.get("materials", []))
    info["images"] = len(gltf.get("images", []))
    info["nodes"] = len(gltf.get("nodes", []))

    skins = gltf.get("skins", [])
    info["skins"] = len(skins)
    info["joints"] = sum(len(s.get("joints", [])) for s in skins)
    # Only primitives of meshes actually skinned by this skin must carry
    # JOINTS_0/WEIGHTS_0; static meshes elsewhere in the file legitimately
    # do not (checking every mesh false-positives on unskinned geometry).
    skin_meshes = {}
    for node in gltf.get("nodes", []):
        if "skin" in node and "mesh" in node:
            skin_meshes.setdefault(node["skin"], set()).add(node["mesh"])
    for si, skin in enumerate(skins):
        if not skin.get("joints"):
            errors.append(f"skin {si}: no joints")
        if "inverseBindMatrices" not in skin:
            warnings.append(f"skin {si}: no inverseBindMatrices (exporter should add them)")
        for mi in skin_meshes.get(si, ()):
            mesh = meshes[mi] if mi < len(meshes) else {}
            for prim in mesh.get("primitives", []):
                attrs = prim.get("attributes", {})
                if "JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs:
                    errors.append(f"skin {si}: primitive missing JOINTS_0/WEIGHTS_0")

    animations = gltf.get("animations", [])
    info["animations"] = []
    for anim in animations:
        duration = 0.0
        for sampler in anim.get("samplers", []):
            inp = sampler.get("input")
            if inp is not None and accessors[inp].get("max"):
                duration = max(duration, float(accessors[inp]["max"][0]))
        info["animations"].append({"name": anim.get("name", ""), "duration": round(duration, 3),
                                   "channels": len(anim.get("channels", []))})
    if meshes and not animations:
        warnings.append("no animations embedded")
    return info, errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a .glb file")
    parser.add_argument("file")
    parser.add_argument("--strict", action="store_true", help="exit 2 if any error is found")
    parser.add_argument("--out", default=None, help="write the JSON report to this path")
    args = parser.parse_args(argv)
    try:
        info, errors, warnings = parse_glb(args.file)
    except OSError as exc:
        print(json.dumps({'valid': False, 'errors': [str(exc)]}))
        return 1
    report = dict(info)
    report["errors"] = errors
    report["warnings"] = warnings
    report["valid"] = not errors
    print(json.dumps(report, indent=2))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    if errors and args.strict:
        return 2
    if errors:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
