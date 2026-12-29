"""Local HTTP server for the [PBR] Material Viewer & Blender Pipeline."""

from __future__ import annotations

import base64
import io
import json
import mimetypes
import threading
import urllib.parse
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional

from PIL import Image

from .blender_bridge import build_blender_pbr_script, send_to_blender_mcp
from .sample_materials import ensure_sample_materials
from .scanner import IMAGE_EXTENSIONS, scan_directory_tree, scan_material_folder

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
        selected = filedialog.askdirectory(title="PBR 재질 폴더 선택")
        return selected or ""
    finally:
        root.destroy()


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
            self._send_json({"status": "ok", "samples_dir": str(SAMPLES_DIR)})
            return

        if parsed.path == "/api/texture":
            self._handle_get_texture(parsed.query)
            return

        if parsed.path.startswith("/api/cache/"):
            self._handle_get_cache(parsed.path.removeprefix("/api/cache/"))
            return

        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()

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

        if parsed.path == "/api/scan":
            self._handle_scan(body)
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


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer instance."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ensure_sample_materials(SAMPLES_DIR)
    return ThreadingHTTPServer((host, port), PBRViewerHandler)


def run_server(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    """Start the PBR Viewer web server."""
    server = create_server(host=host, port=port)
    url = f"http://{host}:{port}"
    print(f"[PBR Viewer] Server running at {url}")
    if open_browser:
        import webbrowser

        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[PBR Viewer] Shutting down...")
    finally:
        server.server_close()
