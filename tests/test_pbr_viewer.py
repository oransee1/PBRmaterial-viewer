"""Tests for PBR map classification, Blender script generation, and HTTP API."""

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from pbr_viewer.blender_bridge import build_blender_pbr_script
from pbr_viewer.sample_materials import ensure_sample_materials
from pbr_viewer.scanner import classify_filename, scan_directory_tree, scan_material_folder
from pbr_viewer.server import create_server


class TestPBRScanner(unittest.TestCase):
    def test_classify_rules_and_colorspace(self) -> None:
        self.assertEqual(classify_filename("rock_BaseColor.png")[0:2], ("basecolor", "sRGB"))
        self.assertEqual(classify_filename("rock_albedo.jpg")[0:2], ("basecolor", "sRGB"))
        self.assertEqual(classify_filename("rock_AO.png")[0:2], ("ao", "Non-Color"))
        self.assertEqual(classify_filename("rock_Roughness.png")[0:2], ("roughness", "Non-Color"))
        self.assertEqual(classify_filename("rock_Gloss.png")[0:2], ("gloss", "Non-Color"))
        self.assertEqual(classify_filename("rock_Normal.png")[0:2], ("normal", "Non-Color"))
        self.assertEqual(classify_filename("rock_Bump.png")[0:2], ("bump", "Non-Color"))
        self.assertEqual(classify_filename("rock_Cavity.png")[0:2], ("cavity", "Non-Color"))
        self.assertEqual(classify_filename("rock_Specular.png")[0:2], ("specular", "Non-Color"))

    def test_sample_materials_and_partial_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ensure_sample_materials(root)
            sets = scan_directory_tree(root)
            self.assertEqual(len(sets), 4)

            by_name = {s.name: s for s in sets}
            self.assertIn("forest_mediterranean_roc", by_name)
            self.assertIn("xdjrbag_2K_Partial", by_name)

            partial = by_name["xdjrbag_2K_Partial"]
            self.assertIn("basecolor", partial.maps)
            self.assertIn("bump", partial.maps)
            self.assertTrue(any("Roughness" in w for w in partial.warnings))

            brick = by_name["Old_Brick_Wall_2K"]
            self.assertIn("gloss", brick.maps)
            self.assertTrue(any("Gloss" in log for log in brick.logs))

    def test_blender_script_contains_protection_and_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ensure_sample_materials(root)
            mat_set = scan_material_folder(root / "forest_mediterranean_roc")
            self.assertIsNotNone(mat_set)
            script = build_blender_pbr_script(mat_set, ao_factor=0.30, flip_normal_y=True)
            self.assertIn("Translucent_Glass_Blue", script)
            self.assertIn("MAT_PREFIX = 'forest_mediterranean_roc'", script)
            self.assertIn('MAT_NAME = f"{MAT_PREFIX}_PBR_Mat"', script)
            self.assertIn("ShaderNodeSeparateColor", script)
            self.assertIn("0.300", script)
            compile(script, "<generated_bpy>", "exec")


class TestHTTPServer(unittest.TestCase):
    def test_api_endpoints(self) -> None:
        server = create_server(host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(f"{base}/api/health") as resp:
                health = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(health["status"], "ok")

            req = urllib.request.Request(
                f"{base}/api/scan",
                data=json.dumps({"use_samples": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as resp:
                scan_data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(scan_data["ok"])
                self.assertGreaterEqual(scan_data["count"], 4)
                first = scan_data["materials"][0]

            bc_path = urllib.parse.quote(first["maps"]["basecolor"]["path"])
            with urllib.request.urlopen(f"{base}/api/texture?path={bc_path}") as resp:
                self.assertEqual(resp.status, 200)
                self.assertTrue(resp.read(4).startswith(b"\x89PNG"))

            req_script = urllib.request.Request(
                f"{base}/api/blender/script",
                data=json.dumps({"folder_path": first["folder_path"]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_script) as resp:
                script_data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(script_data["ok"])
                self.assertIn("ShaderNodeBsdfPrincipled", script_data["script"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
