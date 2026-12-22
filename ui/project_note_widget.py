# ddl_scene_finder/ui/project_note_widget.py
"""
프로젝트 메모 (PROJECT 선택 아래). 내용은 프로젝트 ini 의 [SETTING] note 에 저장됩니다.

  NOTE                                   [🔒]
  ┌──────────────────────────────────────────┐
  │ 메모 내용 (잠겨 있으면 읽기 전용)          │
  └──────────────────────────────────────────┘

- 평소에는 잠김(읽기 전용). 🔒 를 눌러 풀면 수정할 수 있습니다.
- 다시 잠그거나(🔓 클릭 / Ctrl+Enter) 다른 프로젝트로 옮기거나 창을 닫으면
  바뀐 내용이 있을 때 commit_requested(메모) 를 내보냅니다. 실제 ini 저장은 MainWindow 가 합니다.
- 저장에 실패하면 MainWindow 가 set_locked(False) 로 다시 풀어 둡니다 (내용을 잃지 않도록).
"""

from __future__ import annotations

from third_party.fxgui_bridge import QtCore, QtGui, QtWidgets, repolish

# PySide6 는 QtGui, PySide2 는 QtWidgets 에 있음
_QShortcut = getattr(QtGui, "QShortcut", None) or QtWidgets.QShortcut

_PLACEHOLDER_LOCKED = "메모 없음 — 🔒 를 눌러 잠금을 풀면 작성할 수 있습니다."
_PLACEHOLDER_UNLOCKED = "프로젝트 메모 (ini 의 [SETTING] note 에 저장). Ctrl+Enter = 저장하고 잠금"


class ProjectNoteWidget(QtWidgets.QWidget):
    """
    Signals:
        commit_requested(str): 잠금 해제 중에 바뀐 메모를 저장해야 할 때
    """
    commit_requested = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._saved_text = ""

        layout = QtWidgets.QVBoxLayout(self)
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
        self._editor.setMinimumHeight(48)
        self._editor.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        layout.addWidget(self._editor, stretch=1)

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
