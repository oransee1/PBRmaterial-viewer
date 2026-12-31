"""Tests for PBR map classification, Blender script generation, and HTTP API."""

import json
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch

from pbr_viewer.blender_bridge import (
    build_blender_object_import_script,
    build_blender_pbr_script,
    build_export_preview_glb_script,
    import_object_to_blender,
    resolve_blender_executable,
)
from pbr_viewer.lookdev_bake_export import (
    build_export_glb_script,
    build_step5_lookdev_script,
    build_step6_bake_script,
)
from pbr_viewer.sample_materials import ensure_sample_materials
from pbr_viewer.scanner import (
    classify_filename,
    scan_directory_tree,
    scan_material_folder,
    scan_model_tree,
)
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

            # Model scan & raw serving & object script endpoints
            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                (tmp_dir / "chair.obj").write_text("mtllib chair.mtl\nv 0 0 0\n", encoding="utf-8")
                (tmp_dir / "chair.mtl").write_text("newmtl Wood\n", encoding="utf-8")
                (tmp_dir / "sofa.glb").write_bytes(b"glTF\x02\x00\x00\x00")

                req_models = urllib.request.Request(
                    f"{base}/api/models/scan",
                    data=json.dumps({"path": str(tmp_dir), "ext_filter": "all"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_models) as resp:
                    models_data = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(models_data["ok"])
                    self.assertEqual(models_data["count"], 2)
                    obj_item = next(m for m in models_data["models"] if m["ext"] == ".obj")
                    self.assertTrue(obj_item["has_mtl"])
                    self.assertIn("/api/model/raw/", obj_item["preview_url"])

                with urllib.request.urlopen(f"{base}{obj_item['preview_url']}") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("mtllib chair.mtl", resp.read().decode("utf-8"))

                req_obj_script = urllib.request.Request(
                    f"{base}/api/blender/object-script",
                    data=json.dumps({
                        "file_path": obj_item["file_path"],
                        "ext": ".obj",
                        "collection_name": "Imported_Assets",
                        "place_at_cursor": True,
                        "skip_glass_normal_fix": True,
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_obj_script) as resp:
                    obj_script_data = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(obj_script_data["ok"])
                    self.assertIn("bpy.ops.wm.obj_import", obj_script_data["script"])
                    self.assertIn("Imported_Assets", obj_script_data["script"])
        finally:
            server.shutdown()
            server.server_close()


class TestModelImport(unittest.TestCase):
    def test_scan_model_tree_and_filters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.glb").write_bytes(b"glTF")
            (root / "b.fbx").write_bytes(b"Kaydara")
            (root / "c.obj").write_text("v 0 0 0\n", encoding="utf-8")
            (root / "c.mtl").write_text("newmtl m\n", encoding="utf-8")
            (root / "d.usd").write_text("#usda 1.0\n", encoding="utf-8")
            (root / "e.blend").write_bytes(b"BLENDER")

            all_models = scan_model_tree(root, ext_filter="all")
            self.assertEqual(len(all_models), 5)
            by_ext = {m.ext: m for m in all_models}
            self.assertTrue(by_ext[".obj"].has_mtl)
            self.assertEqual(by_ext[".blend"].preview_mode, "blend_cache")
            self.assertEqual(by_ext[".usd"].preview_mode, "blender_only")

            only_fbx = scan_model_tree(root, ext_filter=".fbx")
            self.assertEqual([m.filename for m in only_fbx], ["b.fbx"])

    def test_object_import_script_branches_and_protection(self) -> None:
        cases = [
            (".glb", "bpy.ops.import_scene.gltf"),
            (".gltf", "bpy.ops.import_scene.gltf"),
            (".fbx", "bpy.ops.import_scene.fbx"),
            (".obj", "bpy.ops.wm.obj_import"),
            (".usd", "bpy.ops.wm.usd_import"),
            (".blend", "bpy.data.libraries.load"),
        ]
        for ext, expected_op in cases:
            script = build_blender_object_import_script(f"C:/models/test{ext}", ext=ext)
            self.assertIn(expected_op, script)
            self.assertIn("Imported_Assets", script)
            self.assertIn("Lighting_Rig", script)
            self.assertIn("Architecture_Wall", script)
            self.assertIn("ModelHouse_Floor", script)
            self.assertIn("Translucent_Glass_Blue", script)
            self.assertIn("m_normalized_1to1", script)
            compile(script, f"<generated_obj_{ext}>", "exec")

    def test_import_object_to_blender_payload_and_response(self) -> None:
        mocked_reply = {
            "ok": True,
            "response": '__IMPORT_RESULT__:{"imported_objects": ["Chair_01"], "missing_textures": ["tex/wood.png"], "warnings": ["누락 텍스처 1건 감지"], "bridge_reload_status": "ok"}',
        }
        with patch("pbr_viewer.blender_bridge.send_to_blender_mcp", return_value=mocked_reply) as mock_send:
            res = import_object_to_blender(
                file_path="C:/models/chair.glb",
                ext=".glb",
                collection_name="Imported_Assets",
                place_at_cursor=True,
                scale_mode="m_normalized_1to1",
                deduplicate_materials=True,
                skip_glass_normal_fix=True,
            )
            self.assertTrue(mock_send.called)
            self.assertTrue(res["ok"])
            self.assertEqual(res["payload"]["collection_name"], "Imported_Assets")
            self.assertEqual(res["payload"]["scale_mode"], "m_normalized_1to1")
            self.assertTrue(res["payload"]["place_at_cursor"])
            self.assertTrue(res["payload"]["deduplicate_materials"])
            self.assertTrue(res["payload"]["skip_glass_normal_fix"])
            self.assertEqual(res["imported_objects"], ["Chair_01"])
            self.assertEqual(res["missing_textures"], ["tex/wood.png"])
            self.assertEqual(res["bridge_reload_status"], "ok")

    def test_ui_html_has_tabs_and_disabled_action_button(self) -> None:
        html = (Path(__file__).resolve().parent.parent / "pbr_viewer" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-tab="material"', html)
        self.assertIn('data-tab="model"', html)
        self.assertIn('id="importBlenderBtn" class="btn btn-accent full-width" disabled', html)
        self.assertIn("Imported_Assets", html)


class TestLookdevBakeExport(unittest.TestCase):
    def test_step5_step6_glb_scripts_compile_and_preserve_locks(self) -> None:
        s5 = build_step5_lookdev_script("step4_uv.blend", "step5_lookdev.blend")
        self.assertIn("Translucent_Glass_Blue", s5)
        self.assertIn("Lighting_Rig", s5)
        self.assertIn("Mesh81 Win_Living_Leaf", s5)
        self.assertIn("FrontColor_Frame_Leaf", s5)
        compile(s5, "<step5_lookdev>", "exec")

        s6 = build_step6_bake_script("step5_lookdev.blend", "step6_baked.blend")
        self.assertIn("OPENIMAGEDENOISE", s6)
        self.assertIn("RGB_ALBEDO_NORMAL", s6)
        self.assertIn("2048", s6)
        self.assertIn("bpy.ops.file.pack_all()", s6)
        self.assertIn("Imported_Assets", s6)
        compile(s6, "<step6_bake>", "exec")

        sg = build_export_glb_script("step6_baked.blend", "modelHouse.glb")
        self.assertIn('export_format="GLB"', sg)
        self.assertIn("export_apply=True", sg)
        self.assertIn("export_yup=True", sg)
        compile(sg, "<export_glb>", "exec")


class TestPyQtModelTab(unittest.TestCase):
    def test_model_tab_button_disabled_and_payload(self) -> None:
        import os
        import sys
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        import src.model_tab_widget as mtw

        app = QApplication.instance() or QApplication(sys.argv)
        with patch.object(mtw, "HAS_WEBENGINE", False):
            tab = mtw.ModelTabWidget()
            self.assertFalse(tab.add_object_btn.isEnabled())
            self.assertIsNone(tab.current_import_payload())

            with tempfile.TemporaryDirectory() as tmp:
                glb = Path(tmp) / "chair.glb"
                glb.write_bytes(b"glTF\x02\x00\x00\x00")
                tab.path_input.setText(str(tmp))
                tab.scan_current_path()
                self.assertEqual(tab.table.rowCount(), 1)
                tab.table.selectRow(0)
                self.assertTrue(tab.add_object_btn.isEnabled())
                payload = tab.current_import_payload()
                self.assertIsNotNone(payload)
                self.assertEqual(payload["collection_name"], "Imported_Assets")
                self.assertEqual(payload["scale_mode"], "m_normalized_1to1")
                self.assertTrue(payload["place_at_cursor"])
                self.assertTrue(payload["deduplicate_materials"])
                self.assertTrue(payload["skip_glass_normal_fix"])
        _ = app

    def test_resolve_blender_executable_priority(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_exe = root / "env_blender.exe"
            custom_exe = root / "custom_blender.exe"
            pf_old = root / "Blender 4.2" / "blender.exe"
            pf_new = root / "Blender 5.2" / "blender.exe"
            pf_old.parent.mkdir(parents=True)
            pf_new.parent.mkdir(parents=True)
            for p in (env_exe, custom_exe, pf_old, pf_new):
                p.write_bytes(b"MZ")

            with patch.dict(os.environ, {"BLENDER_PATH": str(env_exe)}):
                self.assertEqual(resolve_blender_executable(custom_path=str(custom_exe), search_roots=[root]), str(env_exe.resolve()))

            with patch.dict(os.environ, {"BLENDER_PATH": ""}):
                self.assertEqual(resolve_blender_executable(custom_path=str(custom_exe), search_roots=[root]), str(custom_exe.resolve()))

            with patch.dict(os.environ, {"BLENDER_PATH": ""}), patch("shutil.which", return_value="C:/which/blender.exe"):
                self.assertEqual(resolve_blender_executable(custom_path=None, search_roots=[root]), "C:/which/blender.exe")

            with patch.dict(os.environ, {"BLENDER_PATH": ""}), patch("shutil.which", return_value=None):
                self.assertEqual(resolve_blender_executable(custom_path=None, search_roots=[root]), str(pf_new.resolve()))

    def test_export_preview_glb_script_compiles(self) -> None:
        script = build_export_preview_glb_script()
        self.assertIn("bpy.ops.export_scene.gltf", script)
        self.assertIn('export_format="GLB"', script)
        self.assertIn("export_apply=True", script)
        compile(script, "<export_preview_glb>", "exec")

    def test_blend_selected_enables_add_button_without_blender_exe(self) -> None:
        import os
        import sys
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        import src.model_tab_widget as mtw

        app = QApplication.instance() or QApplication(sys.argv)
        with patch.object(mtw, "HAS_WEBENGINE", False), patch.object(mtw, "resolve_blender_executable", return_value=None):
            tab = mtw.ModelTabWidget()
            self.assertFalse(tab.add_object_btn.isEnabled())
            with tempfile.TemporaryDirectory() as tmp:
                blend_file = Path(tmp) / "modern_living_room_interior_scene.blend"
                blend_file.write_bytes(b"BLENDER-v305")
                tab.path_input.setText(str(tmp))
                tab.scan_current_path()
                self.assertEqual(tab.table.rowCount(), 1)
                self.assertTrue(tab.add_object_btn.isEnabled())
                self.assertEqual(tab.current_import_payload()["ext"], ".blend")
                if tab._convert_worker is not None:
                    tab._convert_worker.wait(3000)

                fbx_file = Path(tmp) / "modern_living_room_interior_scene.fbx"
                fbx_file.write_bytes(b"Kaydara FBX Binary  \x00")
                tab.path_input.setText(str(fbx_file))
                tab.scan_current_path()
                self.assertEqual(tab.table.rowCount(), 1)
                self.assertTrue(tab.add_object_btn.isEnabled())
                self.assertEqual(tab.current_import_payload()["ext"], ".fbx")
                self.assertIn("progress_dialog_shown", tab.log_box.toPlainText())
                self.assertTrue(tab.progress_dialog.isVisible())
                tab.progress_dialog.close()
                tab.shutdown()
        _ = app

    def test_app_js_has_dynamic_clipping_and_diagnostics(self) -> None:
        js = (Path(__file__).resolve().parent.parent / "pbr_viewer" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("frameCameraToBox", js)
        self.assertIn("Math.max(0.5, diag * 0.002)", js)
        self.assertIn("Math.max(5000, diag * 15)", js)
        self.assertIn("wireOverlayGroup", js)
        self.assertIn("EdgesGeometry", js)
        self.assertIn("wireframe: false", js)
        self.assertIn("THREE.DoubleSide", js)
        self.assertIn("meshCount", js)
        self.assertIn("vertexCount", js)
        self.assertIn("[LARGE_SCALE_FBX]", js)
        self.assertIn("emitModelProgress", js)
        self.assertIn("[PROGRESS_JSON]", js)
        self.assertIn("activeModelRequestId", js)

    def test_progress_bar_request_id_guard_and_error_reset(self) -> None:
        import os
        import sys
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        import src.model_tab_widget as mtw

        app = QApplication.instance() or QApplication(sys.argv)
        with patch.object(mtw, "HAS_WEBENGINE", False):
            tab = mtw.ModelTabWidget()
            tab._current_request_id = 5

            # Stale request_id=4 must be ignored
            tab.handle_model_progress({"request_id": 4, "phase": "parsing", "percent": 60, "message": "old"})
            self.assertEqual(tab.progress_bar.value(), 0)

            # Indeterminate mode
            tab.handle_model_progress({"request_id": 5, "phase": "parsing", "percent": 0, "message": "loading", "indeterminate": True})
            self.assertEqual(tab.progress_bar.minimum(), 0)
            self.assertEqual(tab.progress_bar.maximum(), 0)

            # Matching request_id updates value deterministically
            tab.handle_model_progress({"request_id": 5, "phase": "solid_convert", "percent": 75, "message": "solid"})
            self.assertEqual(tab.progress_bar.maximum(), 100)
            self.assertEqual(tab.progress_bar.value(), 75)

            # Error resets and hides progress bar
            tab.handle_model_progress({"request_id": 5, "phase": "error", "percent": 0, "message": "parse failed"})
            self.assertEqual(tab.progress_bar.value(), 0)
            self.assertTrue(tab.progress_bar.isHidden())
        _ = app

    def test_progress_dialog_lifecycle_and_cancel(self) -> None:
        import os
        import sys
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from src.model_load_progress_dialog import ModelLoadProgressDialog

        app = QApplication.instance() or QApplication(sys.argv)
        dlg = ModelLoadProgressDialog()
        cancelled_ids = []
        dlg.cancel_requested.connect(cancelled_ids.append)

        dlg.present_for_request(10, "modern_living_room_interior_scene.fbx", ".fbx", 68529 * 1024)
        self.assertTrue(dlg.isVisible())
        self.assertEqual(dlg.progress_bar.value(), 0)

        # Mismatched request_id must be ignored
        dlg.update_progress(9, 88, "stale")
        self.assertEqual(dlg.progress_bar.value(), 0)

        # Matching request_id updates progress
        dlg.update_progress(10, 75, "솔리드 변환 중")
        self.assertEqual(dlg.progress_bar.value(), 75)

        # Cancel emits request_id
        dlg._on_cancel_clicked()
        self.assertEqual(cancelled_ids, [10])

        # Error state exposes copy script and close buttons
        dlg.start_request(11, "broken.fbx", ".fbx", 1024)
        dlg.mark_error(11, "FBX parse error")
        self.assertTrue(dlg.btn_cancel.isHidden())
        self.assertFalse(dlg.btn_copy_script.isHidden())
        self.assertFalse(dlg.btn_close.isHidden())
        _ = app

    def test_wheel_drag_mode_default_and_offset_xyz_payload(self) -> None:
        import os
        import sys
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        import src.model_tab_widget as mtw

        app = QApplication.instance() or QApplication(sys.argv)
        with patch.object(mtw, "HAS_WEBENGINE", False):
            tab = mtw.ModelTabWidget()
            self.assertEqual(tab._wheel_drag_mode, "object")
            with tempfile.TemporaryDirectory() as tmp:
                glb = Path(tmp) / "table.glb"
                glb.write_bytes(b"glTF\x02\x00\x00\x00")
                tab.path_input.setText(str(glb))
                tab.scan_current_path()
                tab._on_object_offset_changed([1.25, 0.0, -0.5])
                self.assertEqual(tab.lbl_offset.text(), "1.25, 0.00, -0.50 m")
                tab.chk_apply_offset.setChecked(True)
                payload = tab.current_import_payload()
                self.assertEqual(payload["offset_xyz"], [1.25, 0.0, -0.5])
                script = build_blender_object_import_script(**payload)
                self.assertIn("OFFSET_XYZ = [1.25, 0.0, -0.5]", script)
                compile(script, "<offset_xyz_script>", "exec")

        js = (Path(__file__).resolve().parent.parent / "pbr_viewer" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("MIDDLE: null", js)
        self.assertIn("resetObjectOffset", js)
        self.assertIn("syncWheelMode", js)
        self.assertIn("[OBJECT_OFFSET]", js)
        _ = app

    def test_assimp_fbx_converter_available_and_handles_invalid(self) -> None:
        from pbr_viewer.blender_bridge import convert_fbx_to_glb_cached
        import assimp_py  # noqa: F401
        import trimesh  # noqa: F401

        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "empty.fbx"
            bad.write_bytes(b"not-a-valid-fbx")
            res = convert_fbx_to_glb_cached(bad, Path(tmp) / "cache")
            self.assertFalse(res["ok"])

    def test_close_model_button_resets_to_start(self) -> None:
        import os
        import sys
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        import src.model_tab_widget as mtw

        app = QApplication.instance() or QApplication(sys.argv)
        with patch.object(mtw, "HAS_WEBENGINE", False):
            tab = mtw.ModelTabWidget()
            with tempfile.TemporaryDirectory() as tmp:
                glb = Path(tmp) / "chair.glb"
                glb.write_bytes(b"glTF\x02\x00\x00\x00")
                tab.path_input.setText(str(glb))
                tab.scan_current_path()
                self.assertTrue(tab.add_object_btn.isEnabled())
                tab._on_object_offset_changed([1.0, 2.0, 3.0])
                tab.close_model_btn.click()
                self.assertFalse(tab.add_object_btn.isEnabled())
                self.assertIsNone(tab.current_import_payload())
                self.assertEqual(tab.lbl_offset.text(), "0.00, 0.00, 0.00 m")
                self.assertTrue(tab.progress_dialog.isHidden())
        js = (Path(__file__).resolve().parent.parent / "pbr_viewer" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("resetViewerToStartFromQt", js)
        _ = app


if __name__ == "__main__":
    unittest.main()
