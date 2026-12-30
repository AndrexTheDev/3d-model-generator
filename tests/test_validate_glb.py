import importlib.util
import json
import os
import struct
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "..", "tools", "validate_glb.py")
spec = importlib.util.spec_from_file_location("pmg_validate_glb", PATH)
validate_glb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validate_glb)


def make_glb(path, magic=b"glTF"):
    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "Tri"}],
        "meshes": [{
            "primitives": [{
                "attributes": {"POSITION": 0},
                "indices": 1,
                "material": 0,
            }]
        }],
        "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [1, 0, 0, 1]}}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
             "min": [0, 0, 0], "max": [1, 1, 0]},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
            {"bufferView": 2, "componentType": 5126, "count": 2, "type": "SCALAR",
             "min": [0], "max": [1.5]},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": 36},
            {"buffer": 0, "byteOffset": 36, "byteLength": 6},
            {"buffer": 0, "byteOffset": 44, "byteLength": 8},
        ],
        "buffers": [{"byteLength": 52}],
        "animations": [{
            "name": "idle",
            "channels": [{"sampler": 0, "target": {"node": 0, "path": "rotation"}}],
            "samplers": [{"input": 2, "output": 0, "interpolation": "LINEAR"}],
        }],
    }
    json_bytes = json.dumps(gltf).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    bin_bytes = b"\x00" * 52
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)
    with open(path, "wb") as fh:
        fh.write(magic)
        fh.write(struct.pack("<II", 2, total))
        fh.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        fh.write(json_bytes)
        fh.write(struct.pack("<II", len(bin_bytes), 0x004E4942))
        fh.write(bin_bytes)


class TestValidateGlb(unittest.TestCase):
    def test_valid_minimal_glb(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "tri.glb")
            make_glb(path)
            info, errors, _warnings = validate_glb.parse_glb(path)
            self.assertEqual(errors, [])
            self.assertEqual(info["triangles"], 1)
            self.assertEqual(info["animations"][0]["name"], "idle")
            self.assertEqual(info["animations"][0]["duration"], 1.5)

    def test_bad_magic_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.glb")
            make_glb(path, magic=b"XXXX")
            _info, errors, _w = validate_glb.parse_glb(path)
            self.assertTrue(any("magic" in e for e in errors))

    def test_missing_file_cli(self):
        self.assertEqual(validate_glb.main(["/nonexistent/model.glb"]), 1)


if __name__ == "__main__":
    unittest.main()
