"""Modeless progress popup dialog for 3D model (.fbx/.glb/.obj/.blend) loading."""

from __future__ import annotations

import time
from typing import Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class ModelLoadProgressDialog(QDialog):
    """Non-modal popup showing real-time 3D model parsing/solid/framing progress."""

    cancel_requested = pyqtSignal(int)
    copy_script_requested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("3D 모델 로딩 진행 상황")
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.CustomizeWindowHint
        )
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setMinimumWidth(420)
        self._request_id: int = 0
        self._start_time: float = 0.0
        self._active: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        self.lbl_file = QLabel("-")
        self.lbl_file.setStyleSheet("font-weight: 600; font-size: 13px;")
        self.lbl_file.setWordWrap(True)

        self.lbl_phase = QLabel("준비 중...")
        self.lbl_detail = QLabel("")
        self.lbl_detail.setWordWrap(True)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("%p%")

        self.lbl_elapsed = QLabel("경과 시간: 0.0s")

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_copy_script = QPushButton("bpy 스크립트 복사")
        self.btn_copy_script.hide()
        self.btn_close = QPushButton("닫기")
        self.btn_close.hide()
        self.btn_cancel = QPushButton("취소")
        btn_row.addWidget(self.btn_copy_script)
        btn_row.addWidget(self.btn_close)
        btn_row.addWidget(self.btn_cancel)

        layout.addWidget(self.lbl_file)
        layout.addWidget(self.lbl_phase)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.lbl_detail)
        layout.addWidget(self.lbl_elapsed)
        layout.addLayout(btn_row)

        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(100)
        self._elapsed_timer.timeout.connect(self._update_elapsed)

        self.btn_cancel.clicked.connect(self._on_cancel_clicked)
        self.btn_close.clicked.connect(self.close)
        self.btn_copy_script.clicked.connect(self.copy_script_requested.emit)

    def _update_elapsed(self) -> None:
        if self._active and self._start_time > 0:
            elapsed = time.monotonic() - self._start_time
            self.lbl_elapsed.setText(f"경과 시간: {elapsed:.1f}s")

    def present_for_request(self, request_id: int, file_name: str, ext: str = "", size_bytes: int = 0) -> None:
        """Reset state, center on parent window, and immediately show/raise the dialog."""
        self.start_request(request_id, file_name, ext, size_bytes)
        parent = self.parentWidget()
        if parent is not None and parent.window() is not None:
            center = parent.window().geometry().center()
            self.adjustSize()
            self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)
        self.show()
        self.raise_()
        self.activateWindow()

    def start_request(self, request_id: int, file_name: str, ext: str, size_bytes: int) -> None:
        """Reset dialog state for a new loading request."""
        self._request_id = int(request_id)
        self._start_time = time.monotonic()
        self._active = True

        size_kb = size_bytes / 1024.0
        size_str = f"{size_kb / 1024.0:.2f} MB" if size_kb >= 1024.0 else f"{size_kb:.1f} KB"
        self.lbl_file.setText(f"{file_name} ({ext.upper()}, {size_str})")
        self.lbl_phase.setText("다운로드/파싱 중...")
        self.lbl_detail.setText("")
        self.lbl_elapsed.setText("경과 시간: 0.0s")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.btn_cancel.show()
        self.btn_copy_script.hide()
        self.btn_close.hide()
        self._elapsed_timer.start()

    def update_progress(
        self,
        request_id: int,
        percent: int,
        phase_text: str,
        detail_text: str = "",
        indeterminate: bool = False,
    ) -> None:
        """Update progress bar and labels if request_id matches current request."""
        if int(request_id) != self._request_id or not self._active:
            return
        self.lbl_phase.setText(phase_text or "로딩 중...")
        if detail_text:
            self.lbl_detail.setText(detail_text)
        if indeterminate:
            self.progress_bar.setRange(0, 0)
        else:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(max(0, min(100, int(percent))))

    def mark_completed(self, request_id: int, summary: str = "") -> None:
        """Mark request complete at 100% and auto-close after 400ms."""
        if int(request_id) != self._request_id or not self._active:
            return
        self._active = False
        self._elapsed_timer.stop()
        self._update_elapsed()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.lbl_phase.setText("완료")
        if summary:
            self.lbl_detail.setText(summary)
        elapsed_ms = int((time.monotonic() - self._start_time) * 1000) if self._start_time > 0 else 400
        close_delay = max(400, 300 - elapsed_ms + 300)
        QTimer.singleShot(close_delay, lambda req=self._request_id: self._auto_close_if_matching(req))

    def _auto_close_if_matching(self, req_id: int) -> None:
        if req_id == self._request_id and not self._active:
            self.close()

    def mark_error(self, request_id: int, message: str) -> None:
        """Stop timer and expose error details + bpy script copy fallback."""
        if int(request_id) != self._request_id:
            return
        self._active = False
        self._elapsed_timer.stop()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.lbl_phase.setText("로딩 실패")
        self.lbl_detail.setText(message)
        self.btn_cancel.hide()
        self.btn_copy_script.show()
        self.btn_close.show()

    def _on_cancel_clicked(self) -> None:
        req = self._request_id
        self._active = False
        self._elapsed_timer.stop()
        self.cancel_requested.emit(req)
        self.close()
