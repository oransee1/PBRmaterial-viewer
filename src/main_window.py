"""PyQt6 MainWindow integrating [재질] and [모델] tabs with BlenderMCP (127.0.0.1:9877)."""

from __future__ import annotations

import sys
from typing import Any, Dict, Optional

from PyQt6.QtCore import QCoreApplication, Qt, QUrl
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QStatusBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.bridge_client import import_object_to_blender
from src.model_tab_widget import HAS_WEBENGINE, ModelTabWidget, QWebEngineProfile, QWebEngineView


class MainWindow(QMainWindow):
    """Main desktop window hosting [재질] and [모델] tabs."""

    def __init__(self, viewer_url: str = "http://127.0.0.1:8765", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("BlenderMCP Material & Model Viewer")
        self.resize(1360, 860)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        # Tab 1: [재질]
        self.material_tab = QWidget()
        mat_layout = QVBoxLayout(self.material_tab)
        mat_layout.setContentsMargins(0, 0, 0, 0)
        base_url = viewer_url.rstrip("/")
        if HAS_WEBENGINE:
            self.material_web = QWebEngineView()
            profile = self.material_web.page().profile()
            profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
            self.material_web.page().setBackgroundColor(QColor("#111317"))
            self.material_web.setUrl(QUrl(f"{base_url}/?embed=qt&tab=material"))
            mat_layout.addWidget(self.material_web)
        else:
            self.material_web = None
            mat_layout.addWidget(QLabel(f"[재질] 웹 뷰어 URL: {viewer_url} (PyQt6-WebEngine 미설치)"))
        self.tabs.addTab(self.material_tab, "재질")

        # Tab 2: [모델]
        self.model_tab = ModelTabWidget(viewer_url=f"{base_url}/?embed=qt&tab=model&viewportOnly=1")
        self.model_tab.object_import_requested.connect(self._on_import_object_clicked)
        self.tabs.addTab(self.model_tab, "모델")

        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("준비됨 — BlenderMCP 127.0.0.1:9877 대기")

    def _on_import_object_clicked(self, payload: Dict[str, Any]) -> None:
        self.statusBar().showMessage("Blender(127.0.0.1:9877)로 오브젝트 반입 중...")
        res = import_object_to_blender(**payload)
        if res.get("script"):
            self.model_tab.set_fallback_script(res["script"])

        if not res.get("ok"):
            warn_msg = f"[WARN] {res.get('error', '브리지 연결 실패')} — [bpy 스크립트 클립보드 복사]를 사용하세요."
            self.model_tab.append_log(warn_msg)
            self.statusBar().showMessage(warn_msg)
            return

        imported = res.get("imported_objects", [])
        missing = res.get("missing_textures", [])
        warnings = res.get("warnings", [])
        self.model_tab.append_log(
            f"[OK] Imported_Assets 반입 완료: {imported or payload.get('file_path')} "
            f"(누락 텍스처: {len(missing)}건, 상태: {res.get('bridge_reload_status', 'ok')})"
        )
        for w in warnings:
            self.model_tab.append_log(f"[WARN] {w}")
        self.statusBar().showMessage(f"오브젝트 추가 완료 ({len(imported)}개 → Imported_Assets)")

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.model_tab.shutdown()
        if self.material_web is not None:
            self.material_web.stop()
        super().closeEvent(event)


def main() -> int:
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
