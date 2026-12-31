"""Native PyQt6 [모델] tab widget for local 3D model scanning, preview, and Blender import."""

from __future__ import annotations

import base64
import json
import os
import urllib.parse
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import QSettings, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

try:
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from PyQt6.QtWebEngineWidgets import QWebEngineView

    HAS_WEBENGINE = True
except ImportError:
    QWebEnginePage = None
    QWebEngineProfile = None
    QWebEngineView = None
    HAS_WEBENGINE = False

from pbr_viewer.blender_bridge import (
    build_blender_object_import_script,
    convert_blend_to_glb_cached,
    convert_fbx_to_glb_cached,
    extract_blend_preview_png,
    get_blender_version,
    resolve_blender_executable,
)
from pbr_viewer.scanner import ModelAsset, scan_model_tree
from src.model_load_progress_dialog import ModelLoadProgressDialog

MODEL_FILE_FILTER = "3D Models (*.glb *.gltf *.fbx *.obj *.usd *.blend)"
CACHE_DIR = Path(__file__).resolve().parent.parent / "cache"


if HAS_WEBENGINE:

    class _ModelWebPage(QWebEnginePage):
        """Captures [LARGE_SCALE_FBX], [OBJECT_OFFSET], and [PROGRESS_JSON] console messages."""

        def __init__(self, parent: QWidget, on_large_scale, on_progress=None, on_offset=None) -> None:  # type: ignore[no-untyped-def]
            super().__init__(parent)
            self._on_large_scale = on_large_scale
            self._on_progress = on_progress
            self._on_offset = on_offset

        def javaScriptConsoleMessage(self, level, message: str, lineNumber: int, sourceID: str) -> None:  # type: ignore[override]
            for prefix in ("[PROGRESS_JSON]", "[MODEL_PROGRESS]"):
                if prefix in message and self._on_progress is not None:
                    raw_json = message.split(prefix, 1)[1].strip()
                    try:
                        payload = json.loads(raw_json)
                        if isinstance(payload, dict):
                            self._on_progress(payload)
                    except json.JSONDecodeError:
                        pass
                    return
            if "[OBJECT_OFFSET]" in message and self._on_offset is not None:
                raw_json = message.split("[OBJECT_OFFSET]", 1)[1].strip()
                try:
                    payload = json.loads(raw_json)
                    if isinstance(payload, dict) and isinstance(payload.get("offset"), list):
                        self._on_offset(payload["offset"])
                except json.JSONDecodeError:
                    pass
                return
            if "[LARGE_SCALE_FBX]" in message and self._on_large_scale is not None:
                self._on_large_scale(message.replace("[LARGE_SCALE_FBX]", "").strip())
            super().javaScriptConsoleMessage(level, message, lineNumber, sourceID)

else:
    _ModelWebPage = None  # type: ignore[assignment,misc]


class BlendConvertWorker(QThread):
    """Background worker to convert .blend -> .glb without blocking the PyQt6 UI."""

    finished_result = pyqtSignal(str, dict)

    def __init__(self, blend_path: Path, cache_dir: Path, custom_blender_path: Optional[str] = None) -> None:
        super().__init__()
        self._blend_path = blend_path
        self._cache_dir = cache_dir
        self._custom_blender_path = custom_blender_path

    def run(self) -> None:
        res = convert_blend_to_glb_cached(
            self._blend_path,
            self._cache_dir,
            custom_blender_path=self._custom_blender_path,
        )
        self.finished_result.emit(str(self._blend_path), res)


class FbxConvertWorker(QThread):
    """Background worker to convert .fbx -> .glb using native C++ Assimp."""

    finished_result = pyqtSignal(str, dict)

    def __init__(self, fbx_path: Path, cache_dir: Path) -> None:
        super().__init__()
        self._fbx_path = fbx_path
        self._cache_dir = cache_dir

    def run(self) -> None:
        res = convert_fbx_to_glb_cached(self._fbx_path, self._cache_dir)
        self.finished_result.emit(str(self._fbx_path), res)


class ModelTabWidget(QWidget):
    """PyQt6 [모델] tab widget managing local 3D model scan, preview, and import options."""

    object_import_requested = pyqtSignal(dict)

    def __init__(self, viewer_url: str = "http://127.0.0.1:8765", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._viewer_url = viewer_url
        self._settings = QSettings("BlenderMCP", "MaterialViewerModelTab")
        self._models: List[ModelAsset] = []
        self._filtered: List[ModelAsset] = []
        self._selected: Optional[ModelAsset] = None
        self._last_script: str = ""
        self._web_ready: bool = False
        self._pending_preview_js: Optional[str] = None
        self._blender_exe: Optional[str] = None
        self._blender_version: str = ""
        self._convert_worker: Optional[QThread] = None
        self._active_workers: set[QThread] = set()
        self._current_request_id: int = 0
        self._wheel_drag_mode: str = "object"
        self._object_offset: List[float] = [0.0, 0.0, 0.0]
        self.progress_dialog = ModelLoadProgressDialog(self)
        self.progress_dialog.cancel_requested.connect(self._on_progress_cancel)
        self.progress_dialog.copy_script_requested.connect(self._on_copy_script_clicked)

        self._init_ui()
        self._load_settings()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # Top toolbar
        top_bar = QHBoxLayout()
        self.path_input = QLineEdit()
        self.path_input.setPlaceholderText("3D 모델 폴더 또는 파일 경로 (.glb, .gltf, .fbx, .obj, .usd, .blend)...")

        self.pick_folder_btn = QPushButton("폴더 선택")
        self.pick_file_btn = QPushButton("파일 선택")
        self.pick_blender_btn = QPushButton("blender.exe 지정")
        self.ext_combo = QComboBox()
        self.ext_combo.addItems(["전체", ".glb", ".gltf", ".fbx", ".obj", ".usd", ".blend"])
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("모델 검색...")
        self.refresh_btn = QPushButton("새로고침")
        self.close_model_btn = QPushButton("종료")
        self.close_model_btn.setToolTip("현재 불러온 파일을 종료하고 뷰어 시작점으로 초기화")

        top_bar.addWidget(self.path_input, 3)
        top_bar.addWidget(self.pick_folder_btn)
        top_bar.addWidget(self.pick_file_btn)
        top_bar.addWidget(self.pick_blender_btn)
        top_bar.addWidget(self.ext_combo)
        top_bar.addWidget(self.search_input, 1)
        top_bar.addWidget(self.refresh_btn)
        top_bar.addWidget(self.close_model_btn)
        root.addLayout(top_bar)

        # 3-pane splitter
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left: model table
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["파일명", "확장자", "크기", "동반 자산"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        splitter.addWidget(self.table)

        # Center: WebEngine preview (NoCache) or lightweight metadata fallback
        center_box = QWidget()
        center_layout = QVBoxLayout(center_box)
        center_layout.setContentsMargins(0, 0, 0, 0)
        if HAS_WEBENGINE:
            self.web_view = QWebEngineView()
            page = _ModelWebPage(
                self.web_view,
                on_large_scale=self._on_large_scale_detected,
                on_progress=self.handle_model_progress,
                on_offset=self._on_object_offset_changed,
            )
            self.web_view.setPage(page)
            page.setBackgroundColor(QColor("#111317"))
            profile = page.profile()
            profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
            self.web_view.loadFinished.connect(self._on_web_load_finished)
            self.web_view.renderProcessTerminated.connect(self._on_render_process_terminated)
            self.web_view.setUrl(QUrl(self._viewer_url))
            center_layout.addWidget(self.web_view, 1)
        else:
            self.web_view = None
            self.preview_fallback_label = QLabel(
                "경량 미리보기 모드 (PyQt6-WebEngine 미설치)\n좌측 목록에서 모델을 선택하면 메타데이터와 Blender 반입을 사용할 수 있습니다."
            )
            self.preview_fallback_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.preview_fallback_label.setWordWrap(True)
            center_layout.addWidget(self.preview_fallback_label, 1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("%p% — 대기 중")
        self.progress_bar.hide()
        center_layout.addWidget(self.progress_bar)
        splitter.addWidget(center_box)

        # Right: inspector + bottom action buttons
        right_box = QWidget()
        right_layout = QVBoxLayout(right_box)
        right_layout.setContentsMargins(4, 0, 0, 0)

        info_group = QGroupBox("파일 정보")
        info_form = QFormLayout(info_group)
        self.lbl_format = QLabel("-")
        self.lbl_path = QLabel("-")
        self.lbl_path.setWordWrap(True)
        self.lbl_size = QLabel("-")
        self.lbl_tex = QLabel("-")
        self.lbl_blender = QLabel("-")
        self.lbl_blender.setWordWrap(True)
        self.lbl_offset = QLabel("0.00, 0.00, 0.00 m")
        self.lbl_thumb = QLabel()
        self.lbl_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_thumb.setMaximumHeight(110)
        self.lbl_thumb.hide()
        info_form.addRow("포맷:", self.lbl_format)
        info_form.addRow("경로:", self.lbl_path)
        info_form.addRow("크기:", self.lbl_size)
        info_form.addRow("텍스처/.mtl:", self.lbl_tex)
        info_form.addRow("Blender:", self.lbl_blender)
        info_form.addRow("이동 오프셋:", self.lbl_offset)
        right_layout.addWidget(info_group)
        right_layout.addWidget(self.lbl_thumb)

        opt_group = QGroupBox("Blender 반입 옵션")
        opt_layout = QVBoxLayout(opt_group)
        self.lbl_collection = QLabel("대상 컬렉션: Imported_Assets (고정)")
        self.chk_cursor = QCheckBox("3D 커서 위치에 배치 (place_at_cursor=True)")
        self.chk_cursor.setChecked(True)
        self.chk_scale = QCheckBox("1:1m 스케일 정규화 (m_normalized_1to1)")
        self.chk_scale.setChecked(True)
        self.chk_scale.setEnabled(False)
        self.chk_dedup = QCheckBox("중복 재질 정리 (deduplicate_materials=True)")
        self.chk_dedup.setChecked(True)
        self.chk_skip_glass = QCheckBox("유리 노멀 수정 제외 (skip_glass_normal_fix=True)")
        self.chk_skip_glass.setChecked(True)
        self.chk_apply_offset = QCheckBox("뷰어 이동 오프셋 적용 (offset_xyz)")
        self.chk_apply_offset.setChecked(False)
        opt_layout.addWidget(self.lbl_collection)
        opt_layout.addWidget(self.chk_cursor)
        opt_layout.addWidget(self.chk_scale)
        opt_layout.addWidget(self.chk_dedup)
        opt_layout.addWidget(self.chk_skip_glass)
        opt_layout.addWidget(self.chk_apply_offset)
        right_layout.addWidget(opt_group)

        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumHeight(140)
        right_layout.addWidget(self.log_box)

        self.add_object_btn = QPushButton("오브젝트 추가")
        self.add_object_btn.setEnabled(False)
        self.copy_script_btn = QPushButton("bpy 스크립트 클립보드 복사")
        self.copy_script_btn.setEnabled(False)
        right_layout.addWidget(self.add_object_btn)
        right_layout.addWidget(self.copy_script_btn)

        splitter.addWidget(right_box)
        splitter.setSizes([320, 480, 340])
        root.addWidget(splitter, 1)

        # Signals
        self.pick_folder_btn.clicked.connect(self._on_pick_folder)
        self.pick_file_btn.clicked.connect(self._on_pick_file)
        self.pick_blender_btn.clicked.connect(self._on_pick_blender)
        self.refresh_btn.clicked.connect(self.scan_current_path)
        self.close_model_btn.clicked.connect(self._on_close_model_clicked)
        self.ext_combo.currentTextChanged.connect(self._apply_filter)
        self.search_input.textChanged.connect(self._apply_filter)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.table.cellClicked.connect(lambda _r, _c: self._on_row_selected())
        self.add_object_btn.clicked.connect(self._on_add_object_clicked)
        self.copy_script_btn.clicked.connect(self._on_copy_script_clicked)

    def _load_settings(self) -> None:
        saved_blender = str(self._settings.value("blender_path", "")).strip()
        self._refresh_blender_status(saved_blender or None)

        last_path = str(self._settings.value("last_path", ""))
        if last_path:
            self.path_input.setText(last_path)
        self.chk_cursor.setChecked(bool(self._settings.value("place_at_cursor", True, type=bool)))
        self.chk_dedup.setChecked(bool(self._settings.value("deduplicate_materials", True, type=bool)))
        self.chk_skip_glass.setChecked(bool(self._settings.value("skip_glass_normal_fix", True, type=bool)))
        self._wheel_drag_mode = str(self._settings.value("wheel_drag_mode", "object") or "object")
        if last_path and Path(last_path).exists():
            self.scan_current_path()

    def _refresh_blender_status(self, custom_path: Optional[str] = None) -> None:
        resolved = resolve_blender_executable(custom_path=custom_path)
        self._blender_exe = resolved
        if resolved:
            os.environ["BLENDER_PATH"] = resolved
            self._blender_version = get_blender_version(resolved)
            ver_text = f" ({self._blender_version})" if self._blender_version else ""
            self.lbl_blender.setText(f"{resolved}{ver_text}")
            self.pick_blender_btn.setText("blender.exe 변경")
        else:
            self._blender_version = ""
            self.lbl_blender.setText("미탐지 — [blender.exe 지정] 필요")
            self.pick_blender_btn.setText("blender.exe 지정")

    def _on_pick_blender(self) -> None:
        exe_path, _ = QFileDialog.getOpenFileName(
            self,
            "blender.exe 선택",
            self._blender_exe or r"C:\Program Files\Blender Foundation",
            "Blender Executable (blender.exe);;All Files (*)",
        )
        if not exe_path:
            return
        self._settings.setValue("blender_path", exe_path)
        self._refresh_blender_status(exe_path)
        self.append_log(f"[OK] Blender 경로 설정됨: {self._blender_exe or exe_path}")
        if self._selected is not None and self._selected.ext == ".blend":
            self._sync_web_preview(self._selected)

    def _save_settings(self) -> None:
        self._settings.setValue("last_path", self.path_input.text().strip())
        self._settings.setValue("place_at_cursor", self.chk_cursor.isChecked())
        self._settings.setValue("deduplicate_materials", self.chk_dedup.isChecked())
        self._settings.setValue("skip_glass_normal_fix", self.chk_skip_glass.isChecked())

    def append_log(self, text: str) -> None:
        self.log_box.append(text)

    def _on_pick_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "3D 모델 폴더 선택", self.path_input.text().strip())
        if folder:
            self.path_input.setText(folder)
            self.scan_current_path()

    def _on_pick_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(self, "3D 모델 파일 선택", self.path_input.text().strip(), MODEL_FILE_FILTER)
        if file_path:
            self.path_input.setText(file_path)
            self.scan_current_path()

    def scan_current_path(self) -> None:
        raw = self.path_input.text().strip()
        if not raw:
            return
        target = Path(raw)
        if not target.exists():
            self.append_log(f"[WARN] 경로를 찾을 수 없습니다: {target}")
            return
        self._save_settings()
        self._models = scan_model_tree(target, ext_filter="all")
        self._apply_filter()
        self.append_log(f"스캔 완료: {len(self._models)}개 모델 발견")

    def _apply_filter(self) -> None:
        ext_sel = self.ext_combo.currentText()
        query = self.search_input.text().strip().lower()
        self._filtered = []
        for m in self._models:
            if query and query not in m.filename.lower():
                continue
            if ext_sel != "전체":
                if ext_sel == ".usd" and not m.ext.startswith(".usd"):
                    continue
                elif ext_sel != ".usd" and m.ext != ext_sel:
                    continue
            self._filtered.append(m)

        self.table.setRowCount(len(self._filtered))
        for row, m in enumerate(self._filtered):
            badges: List[str] = []
            if m.has_mtl:
                badges.append("MTL")
            if m.has_textures:
                badges.append(f"TEX({m.texture_count})")
            elif m.ext != ".glb":
                badges.append("NO TEX")
            self.table.setItem(row, 0, QTableWidgetItem(m.filename))
            self.table.setItem(row, 1, QTableWidgetItem(m.ext))
            self.table.setItem(row, 2, QTableWidgetItem(f"{m.size_bytes / 1024:.1f} KB"))
            self.table.setItem(row, 3, QTableWidgetItem(" ".join(badges) or "-"))

        if not self._filtered:
            self._set_selected(None)
        else:
            self.table.blockSignals(True)
            self.table.selectRow(0)
            self.table.blockSignals(False)
            self._set_selected(self._filtered[0])

    def _on_row_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            self._set_selected(None)
            return
        idx = rows[0].row()
        if 0 <= idx < len(self._filtered):
            self._set_selected(self._filtered[idx])

    def _set_selected(self, asset: Optional[ModelAsset]) -> None:
        self._selected = asset
        has_sel = asset is not None
        self.add_object_btn.setEnabled(has_sel)
        self.copy_script_btn.setEnabled(has_sel)

        if asset is None:
            self.lbl_format.setText("-")
            self.lbl_path.setText("-")
            self.lbl_size.setText("-")
            self.lbl_tex.setText("-")
            self._sync_web_preview(None)
            return

        self.lbl_format.setText(f"{asset.ext} ({asset.format_group})")
        self.lbl_path.setText(asset.file_path)
        self.lbl_size.setText(f"{asset.size_bytes / 1024:.1f} KB")
        tex_desc = f"MTL={'예' if asset.has_mtl else '아니오'}, 텍스처={asset.texture_count}개"
        self.lbl_tex.setText(tex_desc)
        self._show_embedded_blend_thumb(asset)
        self._sync_web_preview(asset)

    def _show_embedded_blend_thumb(self, asset: Optional[ModelAsset]) -> None:
        if asset is None or asset.ext != ".blend":
            self.lbl_thumb.clear()
            self.lbl_thumb.hide()
            return
        png_bytes = extract_blend_preview_png(Path(asset.file_path))
        if png_bytes:
            pix = QPixmap()
            if pix.loadFromData(png_bytes, "PNG"):
                self.lbl_thumb.setPixmap(pix.scaledToHeight(100, Qt.TransformationMode.SmoothTransformation))
                self.lbl_thumb.show()
                return
        self.lbl_thumb.clear()
        self.lbl_thumb.hide()

    def _on_large_scale_detected(self, dim_text: str) -> None:
        msg = f"[INFO] 대형 스케일 감지(cm 단위 FBX 가능성: {dim_text}) — Blender 반입 시 m_normalized_1to1 적용"
        self.append_log(msg)
        if self._selected is not None:
            self.lbl_tex.setText(f"{self.lbl_tex.text()} | cm→m 정규화 권장")

    def _on_object_offset_changed(self, offset: List[float]) -> None:
        if len(offset) == 3:
            self._object_offset = [float(offset[0]), float(offset[1]), float(offset[2])]
            self.lbl_offset.setText(
                f"{self._object_offset[0]:.2f}, {self._object_offset[1]:.2f}, {self._object_offset[2]:.2f} m"
            )

    def _on_render_process_terminated(self, status, exit_code: int) -> None:  # type: ignore[no-untyped-def]
        self.progress_bar.hide()
        self.progress_dialog.close()
        self.append_log(f"[WARN] 3D 뷰어 렌더러 프로세스 종료(code={exit_code}) — 뷰어를 복구합니다.")
        if self.web_view is not None:
            self._web_ready = False
            self.web_view.setUrl(QUrl(self._viewer_url))

    def _on_web_load_finished(self, ok: bool) -> None:
        self._web_ready = ok
        if ok and self.web_view is not None:
            self.web_view.page().runJavaScript(
                f"window.setWheelModeFromQt && window.setWheelModeFromQt({json.dumps(self._wheel_drag_mode)});"
            )
            if self._pending_preview_js:
                self.web_view.page().runJavaScript(self._pending_preview_js)
                self._pending_preview_js = None

    def _build_preview_payload(
        self,
        asset: ModelAsset,
        override_glb_path: Optional[str] = None,
        request_id: int = 0,
    ) -> Dict[str, object]:
        if override_glb_path:
            glb_file = Path(override_glb_path)
            token = base64.urlsafe_b64encode(str(glb_file.parent).encode("utf-8")).decode("ascii").rstrip("=")
            preview_url = f"/api/model/raw/{token}/{urllib.parse.quote(glb_file.name)}"
            mtl_url = None
            data = asset.to_dict()
            data["format_group"] = "glb"
            data["preview_mode"] = "direct"
            data["preview_url"] = preview_url
            data["mtl_url"] = mtl_url
            data["request_id"] = request_id
            return data

        token = base64.urlsafe_b64encode(asset.folder_path.encode("utf-8")).decode("ascii").rstrip("=")
        encoded_name = urllib.parse.quote(asset.filename)
        if asset.preview_mode == "direct":
            preview_url = f"/api/model/raw/{token}/{encoded_name}"
            mtl_url = f"/api/model/raw/{token}/{urllib.parse.quote(asset.mtl_filename)}" if asset.mtl_filename else None
        elif asset.preview_mode == "blend_cache":
            preview_url = f"/api/model/blend-glb?path={urllib.parse.quote(asset.file_path)}"
            mtl_url = None
        else:
            preview_url = None
            mtl_url = None
        data = asset.to_dict()
        data["preview_url"] = preview_url
        data["mtl_url"] = mtl_url
        data["request_id"] = request_id
        return data

    def handle_model_progress(self, data: Dict[str, object]) -> None:
        """Update inline QProgressBar and popup dialog if request_id matches."""
        req_id = data.get("requestId") if data.get("requestId") is not None else data.get("request_id")
        if req_id is not None and int(req_id) != self._current_request_id:
            return
        active_req = int(req_id) if req_id is not None else self._current_request_id

        phase = str(data.get("phase", ""))
        msg = str(data.get("message", ""))
        indeterminate = bool(data.get("indeterminate", False))
        percent = int(data.get("percent", 0))

        if phase == "error":
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.progress_bar.hide()
            self.progress_dialog.mark_error(active_req, msg or "파싱 실패")
            if msg:
                self.append_log(f"[WARN] 로드 실패: {msg}")
            return

        self.progress_bar.show()
        if indeterminate:
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setFormat(msg or "로딩 중...")
        else:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(max(0, min(100, percent)))
            self.progress_bar.setFormat(f"%p% — {msg}" if msg else "%p%")

        if phase == "done" or percent >= 100:
            self.progress_dialog.mark_completed(active_req, msg)
            QTimer.singleShot(1200, self.progress_bar.hide)
        else:
            self.progress_dialog.update_progress(active_req, percent, msg, indeterminate=indeterminate)

    def _on_close_model_clicked(self) -> None:
        """Close the currently loaded model and reset the viewer to its starting point."""
        self._current_request_id += 1
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.hide()
        self.progress_dialog.close()

        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.blockSignals(False)
        self._set_selected(None)
        self._object_offset = [0.0, 0.0, 0.0]
        self.lbl_offset.setText("0.00, 0.00, 0.00 m")
        self._run_web_js("window.resetViewerToStartFromQt && window.resetViewerToStartFromQt();")
        self.append_log("[INFO] 현재 불러온 파일을 종료하고 뷰어 시작점으로 초기화했습니다.")

    def _on_progress_cancel(self, req_id: int) -> None:
        if req_id == self._current_request_id:
            self._current_request_id += 1
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.progress_bar.hide()
            self._run_web_js(f"window.cancelModelLoadFromQt && window.cancelModelLoadFromQt({req_id});")
            self.append_log("[INFO] 모델 로딩이 사용자에 의해 취소되었습니다.")

    def shutdown(self) -> None:
        self.progress_dialog.close()
        if self.web_view is not None:
            self.web_view.stop()
        for worker in list(self._active_workers):
            if worker.isRunning():
                worker.quit()
                worker.wait(2000)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.shutdown()
        super().closeEvent(event)

    def _run_web_js(self, js: str) -> None:
        if self.web_view is None:
            return
        if self._web_ready:
            self.web_view.page().runJavaScript(js)
        else:
            self._pending_preview_js = js

    def _sync_web_preview(
        self,
        asset: Optional[ModelAsset],
        override_glb_path: Optional[str] = None,
        skip_fbx_convert: bool = False,
    ) -> None:
        if override_glb_path is None and not skip_fbx_convert:
            self._current_request_id += 1
            if asset is None:
                self.progress_bar.setRange(0, 100)
                self.progress_bar.setValue(0)
                self.progress_bar.hide()
                self.progress_dialog.close()
            else:
                self.progress_bar.setRange(0, 100)
                self.progress_bar.setValue(0)
                self.progress_bar.setFormat(f"%p% — {asset.filename} 준비 중...")
                self.progress_bar.show()
                if asset.preview_mode != "blender_only":
                    self.progress_dialog.present_for_request(
                        self._current_request_id, asset.filename, asset.ext, asset.size_bytes
                    )
                    self.append_log(
                        f"[INFO] progress_dialog_shown request_id={self._current_request_id} file={asset.filename}"
                    )

        req_id = self._current_request_id

        if asset is not None and asset.ext == ".fbx" and override_glb_path is None and not skip_fbx_convert:
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setFormat("Assimp .fbx → .glb 고속 변환 중...")
            self.progress_dialog.update_progress(req_id, 25, "Assimp C++ 고속 변환 중...", indeterminate=True)
            self._run_web_js(
                f"window.setModelStatusFromQt && window.setModelStatusFromQt({json.dumps(asset.filename)}, {json.dumps('Assimp C++ .fbx → .glb 고속 변환 중...')});"
            )
            worker = FbxConvertWorker(Path(asset.file_path), CACHE_DIR)
            self._convert_worker = worker
            self._active_workers.add(worker)
            worker.finished_result.connect(self._on_fbx_converted)
            worker.finished.connect(lambda w=worker: self._active_workers.discard(w))
            worker.start()
            return

        if asset is not None and asset.ext == ".blend" and override_glb_path is None:
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setFormat(".blend → .glb 변환 중...")
            self.append_log(f"미리보기 변환 중... ({asset.filename})")
            self._run_web_js(
                f"window.setModelStatusFromQt && window.setModelStatusFromQt({json.dumps(asset.filename)}, {json.dumps('.blend → .glb 미리보기 변환 중...')});"
            )
            worker = BlendConvertWorker(
                Path(asset.file_path),
                CACHE_DIR,
                custom_blender_path=self._blender_exe,
            )
            self._convert_worker = worker
            self._active_workers.add(worker)
            worker.finished_result.connect(self._on_blend_converted)
            worker.finished.connect(lambda w=worker: self._active_workers.discard(w))
            worker.start()
            return

        if asset is None:
            js = "window.clearModelFromQt && window.clearModelFromQt();"
        else:
            payload_json = json.dumps(
                self._build_preview_payload(asset, override_glb_path=override_glb_path, request_id=req_id),
                ensure_ascii=False,
            )
            js = f"window.previewModelFromQt && window.previewModelFromQt({payload_json});"
        self._run_web_js(js)

    def _on_fbx_converted(self, fbx_path_str: str, res: Dict[str, object]) -> None:
        if self._selected is None or self._selected.file_path != fbx_path_str:
            return
        if not res.get("ok"):
            err = str(res.get("error", "Assimp 변환 실패"))
            self.append_log(f"[WARN] {err} — 기본 FBXLoader로 폴백합니다.")
            self._sync_web_preview(self._selected, skip_fbx_convert=True)
            return
        glb_path = str(res["glb_path"])
        tag = "캐시 히트" if res.get("cached") else "Assimp 고속 변환 완료"
        self.append_log(f"[OK] .fbx → .glb {tag}: {Path(glb_path).name}")
        self.progress_dialog.update_progress(self._current_request_id, 65, "GLB 3D 뷰포트 로딩 중...")
        self._sync_web_preview(self._selected, override_glb_path=glb_path)

    def _on_blend_converted(self, blend_path_str: str, res: Dict[str, object]) -> None:
        if self._selected is None or self._selected.file_path != blend_path_str:
            return
        if not res.get("ok"):
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.progress_bar.hide()
            err = str(res.get("error", ".blend 변환 실패"))
            self.progress_dialog.mark_error(self._current_request_id, err)
            self.append_log(f"[WARN] {err}")
            stderr_tail = str(res.get("stderr_tail", "")).strip()
            if stderr_tail:
                self.append_log(f"[STDERR]\n{stderr_tail}")
            self._run_web_js(
                f"window.setModelStatusFromQt && window.setModelStatusFromQt({json.dumps(self._selected.filename)}, {json.dumps(err)});"
            )
            return
        glb_path = str(res["glb_path"])
        tag = "캐시 히트" if res.get("cached") else "변환 완료"
        self.append_log(f"[OK] .blend → .glb {tag}: {Path(glb_path).name}")
        self._sync_web_preview(self._selected, override_glb_path=glb_path)

    def current_import_payload(self) -> Optional[Dict[str, object]]:
        if self._selected is None:
            return None
        payload: Dict[str, object] = {
            "file_path": self._selected.file_path,
            "ext": self._selected.ext,
            "collection_name": "Imported_Assets",
            "place_at_cursor": self.chk_cursor.isChecked(),
            "scale_mode": "m_normalized_1to1",
            "deduplicate_materials": self.chk_dedup.isChecked(),
            "skip_glass_normal_fix": self.chk_skip_glass.isChecked(),
        }
        if self.chk_apply_offset.isChecked():
            payload["offset_xyz"] = list(self._object_offset)
        return payload

    def set_fallback_script(self, script: str) -> None:
        self._last_script = script

    def _on_add_object_clicked(self) -> None:
        payload = self.current_import_payload()
        if payload is None:
            return
        self._save_settings()
        self.object_import_requested.emit(payload)

    def _on_copy_script_clicked(self) -> None:
        payload = self.current_import_payload()
        if payload is None:
            return
        script = self._last_script or build_blender_object_import_script(**payload)  # type: ignore[arg-type]
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(script)
            self.append_log("bpy 임포트 스크립트를 클립보드에 복사했습니다.")
