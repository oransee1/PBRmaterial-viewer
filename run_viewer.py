"""Launch the PyQt6 native Material & Model Viewer (with embedded local server)."""

from __future__ import annotations

import argparse
import faulthandler
import os
import sys
import threading

faulthandler.enable()
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu-sandbox --ignore-gpu-blocklist")

from pbr_viewer.server import create_server, run_server


def main() -> int:
    parser = argparse.ArgumentParser(description="Material & Model Viewer (PyQt6 Native)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--web-only", action="store_true", help="Run only the local HTTP server without PyQt6 UI")
    parser.add_argument("--open-browser", action="store_true", help="Open external browser (only with --web-only)")
    parser.add_argument("--no-browser", action="store_true", help="Deprecated; external browser is disabled by default")
    args = parser.parse_args()

    if args.web_only:
        run_server(host=args.host, port=args.port, open_browser=bool(args.open_browser and not args.no_browser))
        return 0

    # Start embedded local HTTP server in background (no external browser open)
    server = None
    try:
        server = create_server(host=args.host, port=args.port)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
    except OSError as exc:
        print(f"[WARN] Embedded server ({args.host}:{args.port}) bind skipped: {exc}")

    try:
        from src.main_window import main as qt_main
    except ImportError as exc:
        print(f"[ERROR] PyQt6를 불러올 수 없습니다: {exc}", file=sys.stderr)
        print("PyQt6를 설치하거나 --web-only 옵션을 사용하세요.", file=sys.stderr)
        if server is not None:
            server.shutdown()
            server.server_close()
        return 1

    try:
        return qt_main()
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
