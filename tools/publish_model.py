#!/usr/bin/env python3
"""Publish a generated model into the static site (docs/models/).

Copies the built files into ``docs/models/<id>/`` and updates
``docs/models/index.json`` (newest first).  The id is derived from the model
slug plus a short hash of the GLB, so re-publishing the identical model is a
no-op instead of creating duplicates.

Usage:
    python3 tools/publish_model.py --input-dir out --repo-root .
    python3 tools/publish_model.py --input-dir out --repo-root . --id my-hero-a1b2c3d4
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone


def _read_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def publish(input_dir, repo_root, model_id=None, created_at=None):
    glb_name = None
    meta = None
    recipe = None
    thumb_name = None
    for entry in sorted(os.listdir(input_dir)):
        if entry.endswith(".glb"):
            glb_name = entry
        elif entry.endswith(".meta.json"):
            meta = _read_json(os.path.join(input_dir, entry))
        elif entry.endswith(".recipe.json"):
            recipe = _read_json(os.path.join(input_dir, entry))
        elif entry.lower() in ("thumbnail.jpg", "thumbnail.jpeg", "thumbnail.png"):
            thumb_name = entry
    if not glb_name:
        raise SystemExit(f"no .glb file found in {input_dir}")
    glb_path = os.path.join(input_dir, glb_name)
    with open(glb_path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    slug = (meta or {}).get("slug") or os.path.splitext(glb_name)[0]
    slug = "".join(c if c.isalnum() or c in "-_" else "-" for c in slug.lower()).strip("-") or "model"
    final_id = model_id or f"{slug}-{digest[:8]}"

    models_root = os.path.join(repo_root, "docs", "models")
    dest_dir = os.path.join(models_root, final_id)
    os.makedirs(dest_dir, exist_ok=True)
    shutil.copy2(glb_path, os.path.join(dest_dir, "model.glb"))
    if meta:
        with open(os.path.join(dest_dir, "model.meta.json"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=2)
    if recipe:
        with open(os.path.join(dest_dir, "recipe.json"), "w", encoding="utf-8") as fh:
            json.dump(recipe, fh, indent=2)
    if thumb_name:
        thumb_ext = ".jpg" if thumb_name.lower().endswith((".jpg", ".jpeg")) else ".png"
        shutil.copy2(os.path.join(input_dir, thumb_name),
                     os.path.join(dest_dir, f"thumbnail{thumb_ext}"))
    else:
        thumb_ext = None

    output = (meta or {}).get("output", {})
    entry = {
        "id": final_id,
        "name": (meta or {}).get("name") or slug,
        "generator": (meta or {}).get("generator") or [],
        "preset": (meta or {}).get("preset") or [],
        "seed": (meta or {}).get("seed"),
        "glb": f"models/{final_id}/model.glb",
        "meta": f"models/{final_id}/model.meta.json",
        "recipe": f"models/{final_id}/recipe.json",
        "thumbnail": f"models/{final_id}/thumbnail{thumb_ext}" if thumb_ext else None,
        "draco": bool(output.get("draco", False)),
        "bytes": os.path.getsize(glb_path),
        "sha256": digest,
        "triangles": output.get("triangles"),
        "target_triangles": output.get("target_triangles"),
        "bones": output.get("bones", []),
        "animations": [a.get("name") if isinstance(a, dict) else a for a in output.get("animations", [])],
        "expression": output.get("expression") or (meta or {}).get("expression"),
        "visemes": output.get("visemes") or (meta or {}).get("visemes") or 0,
        "duration_seconds": output.get("duration_seconds"),
        "created_at": created_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    index_path = os.path.join(models_root, "index.json")
    index = []
    if os.path.exists(index_path):
        try:
            loaded = _read_json(index_path)
            if isinstance(loaded, list):
                index = loaded
        except Exception:
            index = []
    index = [e for e in index if e.get("id") != final_id]
    index.insert(0, entry)
    with open(index_path, "w", encoding="utf-8") as fh:
        json.dump(index, fh, indent=2)
        fh.write("\n")
    return entry


def main(argv=None):
    parser = argparse.ArgumentParser(description="Publish a generated model to docs/models/")
    parser.add_argument("--input-dir", default="out")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--id", default=None, help="explicit model id (default: slug-sha8)")
    args = parser.parse_args(argv)
    entry = publish(args.input_dir, args.repo_root, args.id)
    print(f"PUBLISHED id={entry['id']} glb={entry['glb']} bytes={entry['bytes']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
