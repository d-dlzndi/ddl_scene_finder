# ddl_scene_finder/ui/project_note_widget.py
"""
프로젝트 메모 (PROJECT 선택 아래). 내용은 프로젝트 ini 의 [SETTING] note 에 저장됩니다.

  NOTE                                   [🔒]
  ┌──────────────────────────────────────────┐
  │ 메모 내용 (잠겨 있으면 읽기 전용)          │
  └──────────────────────────────────────────┘
                     ━━                        ← 높이 조절 손잡이

- 평소에는 잠김(읽기 전용). 🔒 를 눌러 풀면 수정할 수 있습니다.
- 다시 잠그거나(🔓 클릭 / Ctrl+Enter) 다른 프로젝트로 옮기거나 창을 닫으면
  바뀐 내용이 있을 때 commit_requested(메모) 를 내보냅니다. 실제 ini 저장은 MainWindow 가 합니다.
- 저장에 실패하면 MainWindow 가 set_locked(False) 로 다시 풀어 둡니다 (내용을 잃지 않도록).

높이 조절:
- 메모칸 아래 손잡이(━)를 위아래로 끌면 메모칸 높이가 고정됩니다. 더블클릭 = 자동 높이(옆 SCENE 박스에 맞춤).
- 끌기를 마치면 height_changed(높이, 자동이면 0) 를 내보냅니다. 저장(state.json)은 MainWindow 가 합니다.
"""

from __future__ import annotations

from third_party.fxgui_bridge import QtCore, QtGui, QtWidgets, repolish

# PySide6 는 QtGui, PySide2 는 QtWidgets 에 있음
_QShortcut = getattr(QtGui, "QShortcut", None) or QtWidgets.QShortcut

_PLACEHOLDER_LOCKED = "메모 없음 — 🔒 를 눌러 잠금을 풀면 작성할 수 있습니다."
_PLACEHOLDER_UNLOCKED = "프로젝트 메모 (ini 의 [SETTING] note 에 저장). Ctrl+Enter = 저장하고 잠금"

MIN_EDITOR_HEIGHT = 40
MAX_EDITOR_HEIGHT = 800
AUTO_HEIGHT = 0  # 높이를 고정하지 않음 (레이아웃에 맞춰 늘어남)
_QWIDGETSIZE_MAX = 16777215  # Qt 위젯 최대 크기 (PySide2 / 6 공통 값)


def _event_y(event) -> int:
    """PySide6(globalPosition) / PySide2(globalPos) 호환 마우스 화면 y 좌표."""
    position = event.globalPosition() if hasattr(event, "globalPosition") else event.globalPos()
    return int(position.y())


class _HeightGrip(QtWidgets.QWidget):
    """
    위아래로 끌어 대상 위젯의 높이를 바꾸는 얇은 손잡이.

    Signals:
        dragging(int):  끄는 중 새 높이
        finished():     끌기를 마침
        reset():        더블클릭 (자동 높이로)
    """
    dragging = QtCore.Signal(int)
    finished = QtCore.Signal()
    reset = QtCore.Signal()

    def __init__(self, target: QtWidgets.QWidget, parent=None):
        super().__init__(parent)
        self._target = target
        self._start_y = 0
        self._start_height = 0
        self.setFixedHeight(8)
        self.setCursor(QtCore.Qt.SizeVerCursor)
        self.setToolTip("끌어서 메모칸 높이 조절 · 더블클릭 = 자동 높이")

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self._start_y = _event_y(event)
            self._start_height = self._target.height()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() & QtCore.Qt.LeftButton:
            height = self._start_height + _event_y(event) - self._start_y
            self.dragging.emit(max(MIN_EDITOR_HEIGHT, min(MAX_EDITOR_HEIGHT, height)))
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.finished.emit()
            event.accept()

    def mouseDoubleClickEvent(self, event):
        self.reset.emit()
        event.accept()

    def paintEvent(self, event):
        # 가운데 짧은 가로줄 (테마 글자색을 반투명으로)
        painter = QtGui.QPainter(self)
        color = self.palette().color(QtGui.QPalette.WindowText)
        color.setAlpha(110)
        painter.setPen(QtGui.QPen(color, 2))
        middle_x, middle_y = self.width() // 2, self.height() // 2
        painter.drawLine(middle_x - 14, middle_y, middle_x + 14, middle_y)


class ProjectNoteWidget(QtWidgets.QWidget):
    """
    Signals:
        commit_requested(str): 잠금 해제 중에 바뀐 메모를 저장해야 할 때
        height_changed(int):   손잡이로 메모칸 높이를 바꿨을 때 (자동 높이면 AUTO_HEIGHT)
    """
    commit_requested = QtCore.Signal(str)
    height_changed = QtCore.Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._saved_text = ""
        self._editor_height = AUTO_HEIGHT

        layout = self._layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        head = QtWidgets.QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(QtWidgets.QLabel("NOTE :"))
        head.addStretch()
        self._lock_button = QtWidgets.QToolButton()
        self._lock_button.setCheckable(True)
        self._lock_button.setAutoRaise(True)
        self._lock_button.setProperty("role", "noteLock")
        self._lock_button.toggled.connect(self._on_lock_toggled)
        head.addWidget(self._lock_button)
        layout.addLayout(head)

        self._editor = QtWidgets.QPlainTextEdit()
        self._editor.setProperty("role", "projectNote")
        self._editor.setTabChangesFocus(True)
        self._editor.setMinimumHeight(MIN_EDITOR_HEIGHT)
        self._editor.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        layout.addWidget(self._editor, stretch=1)

        grip = _HeightGrip(self._editor)
        grip.dragging.connect(self.set_editor_height)
        grip.finished.connect(lambda: self.height_changed.emit(self._editor_height))
        grip.reset.connect(self._reset_editor_height)
        layout.addWidget(grip)
        # 높이를 고정하면 남는 공간은 맨 아래 빈칸이 차지해 메모칸이 위에 붙어 있도록 합니다.
        layout.addStretch(0)

        shortcut = _QShortcut(QtGui.QKeySequence("Ctrl+Return"), self._editor)
        shortcut.setContext(QtCore.Qt.WidgetShortcut)
        shortcut.activated.connect(lambda: self.set_locked(True))

        self.set_locked(True)

    # ──────────────────────────────────────────
    # 퍼블릭 API
    # ──────────────────────────────────────────

    @property
    def locked(self) -> bool:
        return self._lock_button.isChecked()

    @property
    def text(self) -> str:
        return self._editor.toPlainText()

    @property
    def is_dirty(self) -> bool:
        return self.text.strip() != self._saved_text.strip()

    def set_note(self, text: str) -> None:
        """프로젝트를 불러왔을 때: 내용을 바꾸고 잠급니다. (저장 요청은 내보내지 않음)"""
        self._saved_text = text
        self._editor.setPlainText(text)
        with QtCore.QSignalBlocker(self._lock_button):
            self._lock_button.setChecked(True)
        self._update_lock_state()

    def mark_saved(self, text: str) -> None:
        self._saved_text = text

    def set_locked(self, locked: bool) -> None:
        self._lock_button.setChecked(locked)  # 바뀌면 _on_lock_toggled

    def commit(self) -> None:
        """잠금 해제 중에 바뀐 내용이 있으면 저장을 요청하고 잠급니다. (프로젝트 전환 / 창 닫기 전)"""
        if not self.locked:
            self.set_locked(True)

    @property
    def editor_height(self) -> int:
        """고정한 메모칸 높이. 자동이면 AUTO_HEIGHT."""
        return self._editor_height

    def set_editor_height(self, height: int) -> None:
        """메모칸 높이를 고정합니다. AUTO_HEIGHT(0 이하)면 고정을 풀어 레이아웃에 맞춥니다."""
        if height <= AUTO_HEIGHT:
            self._editor_height = AUTO_HEIGHT
            self._editor.setMinimumHeight(MIN_EDITOR_HEIGHT)
            self._editor.setMaximumHeight(_QWIDGETSIZE_MAX)
            self._editor.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
            self._set_spare_space_to_editor(True)
        else:
            self._editor_height = max(MIN_EDITOR_HEIGHT, min(MAX_EDITOR_HEIGHT, int(height)))
            self._editor.setFixedHeight(self._editor_height)
            self._editor.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            self._set_spare_space_to_editor(False)

    # ──────────────────────────────────────────
    # 내부
    # ──────────────────────────────────────────

    def _on_lock_toggled(self, locked: bool) -> None:
        self._update_lock_state()
        if locked:
            if self.is_dirty:
                self.commit_requested.emit(self.text)
        else:
            self._editor.setFocus()
            self._editor.moveCursor(QtGui.QTextCursor.End)

    def _set_spare_space_to_editor(self, to_editor: bool) -> None:
        """남는 세로 공간을 메모칸(자동 높이) 또는 맨 아래 빈칸(고정 높이)에 줍니다."""
        layout = self._layout
        layout.setStretch(layout.indexOf(self._editor), 1 if to_editor else 0)
        layout.setStretch(layout.count() - 1, 0 if to_editor else 1)

    def _reset_editor_height(self) -> None:
        self.set_editor_height(AUTO_HEIGHT)
        self.height_changed.emit(AUTO_HEIGHT)

    def _update_lock_state(self) -> None:
        locked = self.locked
        self._editor.setReadOnly(locked)
        self._editor.setPlaceholderText(_PLACEHOLDER_LOCKED if locked else _PLACEHOLDER_UNLOCKED)
        self._editor.setProperty("locked", locked)
        repolish(self._editor)
        self._lock_button.setText("🔒" if locked else "🔓")
        self._lock_button.setToolTip(
            "잠김: 눌러서 메모 수정" if locked else "수정 중: 눌러서 저장하고 잠금 (Ctrl+Enter)"
        )
