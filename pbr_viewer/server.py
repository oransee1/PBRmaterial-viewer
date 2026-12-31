"""Local HTTP server for the [PBR] Material Viewer & Blender Pipeline."""

from __future__ import annotations

import base64
import io
import json
import mimetypes
import os
import threading
import urllib.parse
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional

from PIL import Image

from .blender_bridge import (
    build_blender_object_import_script,
    build_blender_pbr_script,
    convert_blend_to_glb_cached,
    extract_blend_preview_png,
    get_blender_version,
    import_object_to_blender,
    resolve_blender_executable,
    send_to_blender_mcp,
)
from .sample_materials import ensure_sample_materials
from .scanner import (
    IMAGE_EXTENSIONS,
    MODEL_EXTENSIONS,
    scan_directory_tree,
    scan_material_folder,
    scan_model_tree,
)

PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
PROJECT_ROOT = PACKAGE_DIR.parent
CACHE_DIR = PROJECT_ROOT / "cache"
SAMPLES_DIR = PROJECT_ROOT / "samples"

BROWSER_NATIVE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _pick_folder_dialog() -> str:
    """Open a native OS folder selection dialog via tkinter."""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        selected = filedialog.askdirectory(title="PBR 재질 / 모델 폴더 선택")
        return selected or ""
    finally:
        root.destroy()


def _pick_model_file_dialog() -> str:
    """Open a native OS file selection dialog for 3D models."""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        selected = filedialog.askopenfilename(
            title="3D 모델 파일 선택",
            filetypes=[
                ("3D Models", "*.glb *.gltf *.fbx *.obj *.usd *.usda *.usdc *.usdz *.blend"),
                ("glTF / GLB", "*.glb *.gltf"),
                ("FBX", "*.fbx"),
                ("OBJ", "*.obj"),
                ("USD", "*.usd *.usda *.usdc *.usdz"),
                ("Blender", "*.blend"),
                ("All Files", "*.*"),
            ],
        )
        return selected or ""
    finally:
        root.destroy()


def _encode_dir_token(folder_path: str) -> str:
    return base64.urlsafe_b64encode(folder_path.encode("utf-8")).decode("ascii").rstrip("=")


def _decode_dir_token(token: str) -> Path:
    padded = token + "=" * (-len(token) % 4)
    return Path(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")).resolve()


class PBRViewerHandler(SimpleHTTPRequestHandler):
    """HTTP request handler for static UI and PBR API endpoints."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Keep console output clean
        pass

    def _send_json(self, payload: Dict[str, Any], status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/health":
            self._send_json({
                "status": "ok",
                "samples_dir": str(SAMPLES_DIR),
                "static_dir": str(STATIC_DIR),
            })
            return

        if parsed.path == "/api/texture":
            self._handle_get_texture(parsed.query)
            return

        if parsed.path.startswith("/api/cache/"):
            self._handle_get_cache(parsed.path.removeprefix("/api/cache/"))
            return

        if parsed.path.startswith("/api/model/raw/"):
            self._handle_get_model_raw(parsed.path.removeprefix("/api/model/raw/"))
            return

        if parsed.path == "/api/model/blend-glb":
            self._handle_get_blend_glb(parsed.query)
            return

        if parsed.path == "/api/model/blend-thumb":
            self._handle_get_blend_thumb(parsed.query)
            return

        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()

    def end_headers(self) -> None:
        raw_headers = b"".join(getattr(self, "_headers_buffer", [])).lower()
        clean_path = self.path.split("?", 1)[0]
        if b"cache-control:" not in raw_headers and (
            clean_path == "/" or clean_path.endswith((".html", ".js", ".css"))
        ):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
        super().end_headers()

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json({"ok": False, "error": f"Invalid JSON: {exc}"}, HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/pick-folder":
            folder = _pick_folder_dialog()
            self._send_json({"ok": True, "path": folder})
            return

        if parsed.path == "/api/pick-model-file":
            file_path = _pick_model_file_dialog()
            self._send_json({"ok": True, "path": file_path})
            return

        if parsed.path == "/api/scan":
            self._handle_scan(body)
            return

        if parsed.path == "/api/models/scan":
            self._handle_models_scan(body)
            return

        if parsed.path == "/api/cache_thumbnail":
            self._handle_cache_thumbnail(body)
            return

        if parsed.path == "/api/blender/script":
            self._handle_blender_script(body)
            return

        if parsed.path == "/api/blender/import":
            self._handle_blender_import(body)
            return

        if parsed.path == "/api/blender/object-script":
            self._handle_blender_object_script(body)
            return

        if parsed.path == "/api/blender/import-object":
            self._handle_blender_import_object(body)
            return

        if parsed.path == "/api/blender/set-path":
            self._handle_blender_set_path(body)
            return

        self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)

    def _handle_get_texture(self, query: str) -> None:
        params = urllib.parse.parse_qs(query)
        raw_path = params.get("path", [""])[0]
        if not raw_path:
            self._send_json({"ok": False, "error": "Missing path"}, HTTPStatus.BAD_REQUEST)
            return

        file_path = Path(raw_path)
        if not file_path.is_file() or file_path.suffix.lower() not in IMAGE_EXTENSIONS:
            self._send_json({"ok": False, "error": "File not found"}, HTTPStatus.NOT_FOUND)
            return

        ext = file_path.suffix.lower()
        if ext in BROWSER_NATIVE_EXTS:
            data = file_path.read_bytes()
            mime, _ = mimetypes.guess_type(str(file_path))
            mime = mime or "application/octet-stream"
        else:
            # Convert TGA/TIFF/BMP/etc. to PNG so any browser WebGL loader can use it
            try:
                with Image.open(file_path) as img:
                    buf = io.BytesIO()
                    img.convert("RGBA").save(buf, format="PNG")
                    data = buf.getvalue()
                mime = "image/png"
            except Exception as exc:
                self._send_json({"ok": False, "error": f"Image decode failed: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=3600")
        self.end_headers()
        self.wfile.write(data)

    def _handle_get_cache(self, filename: str) -> None:
        safe_name = Path(filename).name
        target = CACHE_DIR / safe_name
        if not target.is_file():
            self._send_json({"ok": False, "error": "Not cached"}, HTTPStatus.NOT_FOUND)
            return
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _handle_scan(self, body: Dict[str, Any]) -> None:
        use_samples = bool(body.get("use_samples", False))
        raw_path = str(body.get("path", "")).strip()

        if use_samples or not raw_path:
            ensure_sample_materials(SAMPLES_DIR)
            target = SAMPLES_DIR
        else:
            target = Path(raw_path)

        if not target.exists() or not target.is_dir():
            self._send_json({"ok": False, "error": f"폴더를 찾을 수 없습니다: {target}"}, HTTPStatus.BAD_REQUEST)
            return

        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        materials = scan_directory_tree(target)
        items = []
        for mat in materials:
            d = mat.to_dict()
            cache_file = CACHE_DIR / f"{mat.id}.png"
            d["cached_thumbnail"] = f"/api/cache/{mat.id}.png" if cache_file.is_file() else None
            items.append(d)

        self._send_json({
            "ok": True,
            "root_path": str(target.resolve()),
            "count": len(items),
            "materials": items,
        })

    def _handle_cache_thumbnail(self, body: Dict[str, Any]) -> None:
        mat_id = Path(str(body.get("id", ""))).name
        data_url = str(body.get("data_url", ""))
        if not mat_id or not data_url.startswith("data:image/png;base64,"):
            self._send_json({"ok": False, "error": "Invalid thumbnail payload"}, HTTPStatus.BAD_REQUEST)
            return

        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        b64 = data_url.split(",", 1)[1]
        raw_png = base64.b64decode(b64)
        (CACHE_DIR / f"{mat_id}.png").write_bytes(raw_png)
        self._send_json({"ok": True, "url": f"/api/cache/{mat_id}.png"})

    def _build_script_from_body(self, body: Dict[str, Any]) -> Optional[str]:
        folder_path = Path(str(body.get("folder_path", "")).strip())
        mat_set = scan_material_folder(folder_path)
        if mat_set is None:
            return None
        return build_blender_pbr_script(
            mat_set=mat_set,
            ao_factor=float(body.get("ao_factor", 0.30)),
            use_cavity=bool(body.get("use_cavity", False)),
            flip_normal_y=bool(body.get("flip_normal_y", False)),
            use_bump_with_normal=bool(body.get("use_bump_with_normal", False)),
            use_specular=bool(body.get("use_specular", False)),
        )

    def _handle_blender_script(self, body: Dict[str, Any]) -> None:
        script = self._build_script_from_body(body)
        if script is None:
            self._send_json({"ok": False, "error": "유효한 PBR 폴더가 아닙니다."}, HTTPStatus.BAD_REQUEST)
            return
        self._send_json({"ok": True, "script": script})

    def _handle_blender_import(self, body: Dict[str, Any]) -> None:
        script = self._build_script_from_body(body)
        if script is None:
            self._send_json({"ok": False, "error": "유효한 PBR 폴더가 아닙니다."}, HTTPStatus.BAD_REQUEST)
            return
        host = str(body.get("host", "127.0.0.1"))
        port = int(body.get("port", 9877))
        result = send_to_blender_mcp(script, host=host, port=port)
        result["script"] = script
        self._send_json(result)

    def _handle_models_scan(self, body: Dict[str, Any]) -> None:
        raw_path = str(body.get("path", "")).strip()
        ext_filter = str(body.get("ext_filter", "all")).strip()
        if not raw_path:
            self._send_json({"ok": False, "error": "스캔할 모델 폴더 또는 파일 경로를 입력하세요."}, HTTPStatus.BAD_REQUEST)
            return

        target = Path(raw_path)
        if not target.exists():
            self._send_json({"ok": False, "error": f"경로를 찾을 수 없습니다: {target}"}, HTTPStatus.BAD_REQUEST)
            return

        models = scan_model_tree(target, ext_filter=ext_filter)
        items = []
        for m in models:
            d = m.to_dict()
            token = _encode_dir_token(m.folder_path)
            encoded_name = urllib.parse.quote(m.filename)
            if m.preview_mode == "direct":
                d["preview_url"] = f"/api/model/raw/{token}/{encoded_name}"
                d["mtl_url"] = f"/api/model/raw/{token}/{urllib.parse.quote(m.mtl_filename)}" if m.mtl_filename else None
            elif m.preview_mode == "blend_cache":
                d["preview_url"] = f"/api/model/blend-glb?path={urllib.parse.quote(m.file_path)}"
                d["mtl_url"] = None
            else:
                d["preview_url"] = None
                d["mtl_url"] = None
            items.append(d)

        self._send_json({
            "ok": True,
            "root_path": str(target.resolve()),
            "count": len(items),
            "models": items,
        })

    def _handle_get_model_raw(self, sub_path: str) -> None:
        parts = sub_path.split("/", 1)
        if len(parts) != 2 or not parts[0] or not parts[1]:
            self._send_json({"ok": False, "error": "Invalid model resource path"}, HTTPStatus.BAD_REQUEST)
            return
        try:
            base_dir = _decode_dir_token(parts[0])
        except Exception:
            self._send_json({"ok": False, "error": "Invalid directory token"}, HTTPStatus.BAD_REQUEST)
            return

        rel = urllib.parse.unquote(parts[1]).lstrip("/\\")
        target = (base_dir / rel).resolve()
        try:
            target.relative_to(base_dir)
        except ValueError:
            self._send_json({"ok": False, "error": "Forbidden path"}, HTTPStatus.FORBIDDEN)
            return

        if not target.is_file():
            self._send_json({"ok": False, "error": f"File not found: {rel}"}, HTTPStatus.NOT_FOUND)
            return

        ext = target.suffix.lower()
        allowed = MODEL_EXTENSIONS | IMAGE_EXTENSIONS | {".mtl", ".bin"}
        if ext not in allowed:
            self._send_json({"ok": False, "error": "Unsupported file type"}, HTTPStatus.FORBIDDEN)
            return

        data = target.read_bytes()
        mime_map = {
            ".glb": "model/gltf-binary",
            ".gltf": "model/gltf+json",
            ".obj": "text/plain; charset=utf-8",
            ".mtl": "text/plain; charset=utf-8",
            ".fbx": "application/octet-stream",
            ".bin": "application/octet-stream",
        }
        mime = mime_map.get(ext) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _handle_get_blend_glb(self, query: str) -> None:
        params = urllib.parse.parse_qs(query)
        raw_path = params.get("path", [""])[0]
        custom_blender = params.get("blender_path", [""])[0] or getattr(self.server, "custom_blender_path", "")
        if not raw_path:
            self._send_json({"ok": False, "error": "Missing path"}, HTTPStatus.BAD_REQUEST)
            return

        res = convert_blend_to_glb_cached(Path(raw_path), CACHE_DIR, custom_blender_path=custom_blender or None)
        if not res.get("ok"):
            self._send_json(res, HTTPStatus.UNPROCESSABLE_ENTITY)
            return

        glb_path = Path(res["glb_path"])
        data = glb_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "model/gltf-binary")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=3600")
        self.end_headers()
        self.wfile.write(data)

    def _handle_get_blend_thumb(self, query: str) -> None:
        params = urllib.parse.parse_qs(query)
        raw_path = params.get("path", [""])[0]
        if not raw_path:
            self._send_json({"ok": False, "error": "Missing path"}, HTTPStatus.BAD_REQUEST)
            return
        png_bytes = extract_blend_preview_png(Path(raw_path))
        if not png_bytes:
            self._send_json({"ok": False, "error": "No embedded preview"}, HTTPStatus.NOT_FOUND)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(png_bytes)))
        self.end_headers()
        self.wfile.write(png_bytes)

    def _handle_blender_set_path(self, body: Dict[str, Any]) -> None:
        raw_exe = str(body.get("blender_path", "")).strip()
        resolved = resolve_blender_executable(custom_path=raw_exe or None)
        if not resolved:
            self._send_json({"ok": False, "error": "유효한 blender.exe 경로가 아닙니다."}, HTTPStatus.BAD_REQUEST)
            return
        self.server.custom_blender_path = resolved  # type: ignore[attr-defined]
        os.environ["BLENDER_PATH"] = resolved
        version = get_blender_version(resolved)
        self._send_json({"ok": True, "blender_path": resolved, "version": version})

    def _handle_blender_object_script(self, body: Dict[str, Any]) -> None:
        file_path = str(body.get("file_path", "")).strip()
        if not file_path or not Path(file_path).is_file():
            self._send_json({"ok": False, "error": "유효한 3D 모델 파일이 아닙니다."}, HTTPStatus.BAD_REQUEST)
            return
        script = build_blender_object_import_script(
            file_path=file_path,
            ext=str(body.get("ext", "")),
            collection_name=str(body.get("collection_name", "Imported_Assets")),
            place_at_cursor=bool(body.get("place_at_cursor", True)),
            scale_mode=str(body.get("scale_mode", "m_normalized_1to1")),
            deduplicate_materials=bool(body.get("deduplicate_materials", True)),
            skip_glass_normal_fix=bool(body.get("skip_glass_normal_fix", True)),
        )
        self._send_json({"ok": True, "script": script})

    def _handle_blender_import_object(self, body: Dict[str, Any]) -> None:
        file_path = str(body.get("file_path", "")).strip()
        if not file_path or not Path(file_path).is_file():
            self._send_json({"ok": False, "error": "유효한 3D 모델 파일이 아닙니다."}, HTTPStatus.BAD_REQUEST)
            return
        result = import_object_to_blender(
            file_path=file_path,
            ext=str(body.get("ext", "")),
            collection_name=str(body.get("collection_name", "Imported_Assets")),
            place_at_cursor=bool(body.get("place_at_cursor", True)),
            scale_mode=str(body.get("scale_mode", "m_normalized_1to1")),
            deduplicate_materials=bool(body.get("deduplicate_materials", True)),
            skip_glass_normal_fix=bool(body.get("skip_glass_normal_fix", True)),
            host=str(body.get("host", "127.0.0.1")),
            port=int(body.get("port", 9877)),
        )
        self._send_json(result)


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer instance."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ensure_sample_materials(SAMPLES_DIR)
    return ThreadingHTTPServer((host, port), PBRViewerHandler)


def run_server(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    """Start the PBR Viewer web server."""
    server = create_server(host=host, port=port)
    url = f"http://{host}:{port}"
    index_path = (STATIC_DIR / "index.html").resolve()
    has_tab_model_btn = False
    if index_path.is_file():
        has_tab_model_btn = "tabModelBtn" in index_path.read_text(encoding="utf-8", errors="replace")
    print(f"[PBR Viewer] Server running at {url}")
    print(f"[PBR Viewer] serving_dir={STATIC_DIR.resolve()}")
    print(
        f"[PBR Viewer] index_html={index_path} "
        f"mtime={index_path.stat().st_mtime:.3f} has_tab_model_btn={has_tab_model_btn}"
    )
    for fname in ("app.js", "styles.css"):
        fpath = (STATIC_DIR / fname).resolve()
        if fpath.is_file():
            print(f"[PBR Viewer]   {fname}: mtime={fpath.stat().st_mtime:.3f} ({fpath.stat().st_size} bytes)")
    if open_browser:
        import webbrowser

        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[PBR Viewer] Shutting down...")
    finally:
        server.server_close()
