# ddl_scene_finder/ui/dcc_tracker.py
"""
다른 프로그램(DCC) 창 제목으로 현재 씬 파일 경로를 읽습니다. (Windows standalone 전용)

DccTracker (동작)
  - DCC 창이 맨 앞으로 오는 "시점"에 그 창 제목을 한 번 읽습니다. (포커스 이벤트, 폴링 없음)
  - DCC 가 아닌 창으로 포커스가 옮겨가도 마지막 DCC 는 기억합니다.
  - 자동 반복(선택): 마지막 DCC 창이 뒤에 있어도 N 초마다 제목을 다시 읽습니다.
  - 마지막 DCC 창이 닫히면 추적을 멈춥니다.
  - 감지한 경로가 이전과 다를 때만 scene_detected 를 내보냅니다.
    제목에 경로가 없으면 (저장 안 된 씬) 무시합니다.
  - dcc.ini 가 바뀌면 다음 감지 때 다시 읽습니다.

DccTrackWidget (표시)
  [🔓] [Houdini · scene_v003.hip]
   락    추적 중인 프로그램 / 파일. 클릭하면 지금 바로 적용
"""

from __future__ import annotations

import os
from typing import Optional

from third_party.fxgui_bridge import QtCore, QtWidgets, repolish
from core import window_probe
from core.dcc_registry import DccProgram, DccRegistry, load_dcc_registry

_LABEL_MAX_WIDTH = 240


class DccTracker(QtCore.QObject):
    """
    Signals:
        scene_detected(path, dcc_name):   새 씬 경로를 감지했을 때 (이전과 같은 경로면 내보내지 않음)
        tracking_changed(dcc_name, path): 추적 대상 / 표시 정보가 바뀌었을 때.
                                          dcc_name 이 "" 이면 추적 중 아님, path 가 "" 이면 경로 없는 제목.
    """
    scene_detected = QtCore.Signal(str, str)
    tracking_changed = QtCore.Signal(str, str)

    def __init__(self, registry_path: str, parent=None):
        super().__init__(parent)
        self._registry_path = registry_path
        self._registry_mtime: Optional[float] = None
        self._registry = DccRegistry()
        self._reload_registry_if_changed()

        self._hwnd = 0
        self._program: Optional[DccProgram] = None
        self._title_path = ""     # 추적 중인 창 제목의 현재 경로 (표시용)
        self._detected_path = ""  # 마지막으로 scene_detected 로 알린 경로

        self._watcher = window_probe.ForegroundWatcher(self._on_foreground_changed)
        self._refresh_timer = QtCore.QTimer(self)
        self._refresh_timer.timeout.connect(self._on_refresh_timer)

    # ──────────────────────────────────────────
    # 퍼블릭 API
    # ──────────────────────────────────────────

    @staticmethod
    def is_supported() -> bool:
        return window_probe.AVAILABLE

    @property
    def running(self) -> bool:
        return self._watcher.running

    @property
    def dcc_name(self) -> str:
        return self._program.name if self._program else ""

    @property
    def scene_path(self) -> str:
        """추적 중인 창 제목의 씬 경로 (없으면 빈 문자열)."""
        return self._title_path

    def start(self) -> bool:
        if not self._watcher.start():
            print("[ddl_scene_finder] DCC 창 추적을 시작하지 못했습니다.")
            return False
        return True

    def stop(self) -> None:
        self._watcher.stop()
        self._refresh_timer.stop()
        self._stop_tracking()

    def set_auto_refresh(self, enabled: bool, interval_seconds: int) -> None:
        """마지막 DCC 창 제목을 interval_seconds 마다 다시 읽을지 설정합니다."""
        if enabled:
            self._refresh_timer.start(max(1, int(interval_seconds)) * 1000)
        else:
            self._refresh_timer.stop()

    # ──────────────────────────────────────────
    # 내부
    # ──────────────────────────────────────────

    def _reload_registry_if_changed(self) -> None:
        try:
            mtime = os.path.getmtime(self._registry_path)
        except OSError:
            mtime = None
        if mtime != self._registry_mtime:
            self._registry_mtime = mtime
            self._registry = load_dcc_registry(self._registry_path)

    def _on_foreground_changed(self, hwnd: int) -> None:
        self._reload_registry_if_changed()
        program = self._registry.find(window_probe.window_process_name(hwnd))
        if program is None:
            # DCC 가 아닌 창: 마지막 DCC 는 기억하되, 그 창이 닫혔으면 추적을 멈춤
            if self._hwnd and not window_probe.is_window(self._hwnd):
                self._stop_tracking()
            return
        self._hwnd = window_probe.root_window(hwnd)  # 떠 있는 패널이면 메인 창 제목을 읽음
        self._program = program
        self._read_title()

    def _on_refresh_timer(self) -> None:
        if not self._hwnd:
            return
        if window_probe.is_window(self._hwnd):
            self._read_title()
        else:
            self._stop_tracking()

    def _read_title(self) -> None:
        path = self._program.scene_path_from_title(window_probe.window_title(self._hwnd))
        self._title_path = path
        self.tracking_changed.emit(self._program.name, path)
        if path and os.path.normcase(path) != os.path.normcase(self._detected_path):
            self._detected_path = path
            self.scene_detected.emit(path, self._program.name)

    def _stop_tracking(self) -> None:
        was_tracking = self._program is not None
        self._hwnd = 0
        self._program = None
        self._title_path = ""
        self._detected_path = ""  # 다시 열면 같은 씬이어도 새로 적용
        if was_tracking:
            self.tracking_changed.emit("", "")


class DccTrackWidget(QtWidgets.QWidget):
    """
    락 버튼 + 추적 상태. SOURCE 입력란 옆에 둡니다.

    Signals:
        lock_toggled(bool): 락 버튼을 눌렀을 때
        apply_requested():  추적 표시를 눌렀을 때 (락과 관계없이 지금 바로 적용)
    """
    lock_toggled = QtCore.Signal(bool)
    apply_requested = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self._lock_button = QtWidgets.QToolButton()
        self._lock_button.setCheckable(True)
        self._lock_button.setAutoRaise(True)
        self._lock_button.setProperty("role", "dccLock")
        self._lock_button.toggled.connect(self._on_lock_toggled)
        layout.addWidget(self._lock_button)

        self._status_button = QtWidgets.QToolButton()
        self._status_button.setAutoRaise(True)
        self._status_button.setProperty("role", "dccStatus")
        self._status_button.clicked.connect(self.apply_requested)
        layout.addWidget(self._status_button)

        self._dcc_name = ""
        self._path = ""
        self._pending = False
        self._update_lock_button()
        self.set_tracking("", "")

    @property
    def locked(self) -> bool:
        return self._lock_button.isChecked()

    def set_tracking(self, dcc_name: str, path: str) -> None:
        self._dcc_name, self._path = dcc_name, path
        if not dcc_name:
            text, tip = "DCC 대기 중", "DCC 프로그램 창을 선택하면 그 씬 파일 경로를 읽습니다."
        elif not path:
            text, tip = f"{dcc_name} · 경로 없음", f"{dcc_name}: 제목에 씬 파일 경로가 없습니다 (저장 안 된 씬)."
        else:
            text = f"{dcc_name} · {os.path.basename(path)}"
            tip = f"{dcc_name}: {path}\n클릭하면 지금 이 경로를 적용합니다."
        metrics = self._status_button.fontMetrics()
        self._status_button.setText(metrics.elidedText(text, QtCore.Qt.ElideMiddle, _LABEL_MAX_WIDTH))
        self._status_button.setToolTip(tip)
        self._status_button.setEnabled(bool(path))

    def set_pending(self, pending: bool) -> None:
        """락 중에 새 씬이 감지되어 적용 대기 중인지 표시합니다."""
        self._pending = pending
        if self._status_button.property("pending") != pending:
            self._status_button.setProperty("pending", pending)
            repolish(self._status_button)
        self._update_lock_button()

    def _on_lock_toggled(self, locked: bool) -> None:
        self._update_lock_button()
        self.lock_toggled.emit(locked)

    def _update_lock_button(self) -> None:
        if self.locked:
            self._lock_button.setText("🔒")
            tip = "잠김: DCC 를 선택해도 씬넘버를 바꾸지 않습니다. 눌러서 해제."
            if self._pending:
                tip += "\n해제하면 대기 중인 새 씬을 적용합니다."
        else:
            self._lock_button.setText("🔓")
            tip = "DCC 를 선택하면 그 씬으로 씬넘버를 바꿉니다. 눌러서 잠금."
        self._lock_button.setToolTip(tip)
