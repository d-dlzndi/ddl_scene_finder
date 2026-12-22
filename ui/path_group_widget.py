# ddl_scene_finder/ui/path_group_widget.py
"""
PathEntry 하나(ini 의 PATH_* 섹션)를 표현하는 그룹 위젯.

  PathGroupWidget (QGroupBox)
  └── RuleRow × rule 개수
      ├── rule 키 라벨 (rule, rule_wip, rule_file_name ...)
      ├── 경로 표시 (읽기 전용)
      └── SHOW(파랑) / CREATE(빨강) 또는 OPEN(노랑) / COPY

폴더 rule 행:   존재 여부를 백그라운드에서 확인한 뒤 SHOW / CREATE / OPEN 상태를 갱신합니다.
                CREATE 자리는 폴더가 있으면 OPEN 으로 바뀝니다 (CREATE 를 끈 섹션도 OPEN 은 표시).
                OPEN = 그 폴더에서 파일을 하나 골라 연결된 프로그램으로 실행 (탐색기에서 더블클릭과 같음).
파일명 rule 행: 폴더가 아니라 씬 파일 이름 규칙이므로 존재 검사를 하지 않고 COPY 만 제공합니다.

이 위젯은 직접 디스크를 조회하지 않습니다. update_values() 가 확인할 경로 목록을 돌려주면
MainWindow 가 PathExistenceChecker 로 확인하고, 결과를 apply_existence() 로 전달합니다.
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Dict, Iterable, List, Optional

from third_party.fxgui_bridge import (
    STATUS_INFO, STATUS_SUCCESS, STATUS_WARNING, QtCore, QtWidgets, repolish,
)
from core.ini_parser import PathEntry, is_name_rule_key
from core.path_resolver import resolve_rule

_STATE_CHECKING = "checking"
_STATE_EXISTS = "exists"
_STATE_MISSING = "missing"

_KEY_LABEL_WIDTH = 96
_BUTTON_WIDTHS = {"SHOW": 58, "CREATE": 62, "OPEN": 62, "COPY": 54}

_ACTION_CREATE = "create"   # 폴더 없음: 폴더 만들기 (빨강)
_ACTION_OPEN = "open"       # 폴더 있음: 파일 골라 실행 (노랑)


def open_in_file_browser(path: str) -> None:
    """
    OS 기본 동작으로 경로를 엽니다. 폴더는 파일 탐색기로, 파일은 연결된 프로그램으로 실행
    (.ma → Maya, .hip → Houdini ...). 탐색기에서 더블클릭한 것과 같습니다.
    """
    if sys.platform == "win32":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def _make_button(text: str, retain_size: bool = True) -> QtWidgets.QPushButton:
    button = QtWidgets.QPushButton(text)
    button.setFixedWidth(_BUTTON_WIDTHS[text])
    if retain_size:
        # 숨겨도 자리를 유지해 행 사이 버튼 열이 어긋나지 않도록 합니다.
        policy = button.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        button.setSizePolicy(policy)
    return button


# ──────────────────────────────────────────────
# rule 한 줄
# ──────────────────────────────────────────────

class RuleRow(QtWidgets.QWidget):
    copy_requested = QtCore.Signal(str)
    create_requested = QtCore.Signal(str)
    open_requested = QtCore.Signal(str)
    show_requested = QtCore.Signal(str)

    def __init__(self, rule_key: str, can_create: bool, parent=None):
        super().__init__(parent)
        self.rule_key = rule_key
        self.is_folder_rule = not is_name_rule_key(rule_key)
        self._can_create = can_create and self.is_folder_rule
        self._path = ""
        self._build_ui()

    @property
    def path(self) -> str:
        return self._path

    def _build_ui(self):
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(2, 1, 2, 1)
        layout.setSpacing(4)

        key_label = QtWidgets.QLabel(self.rule_key)
        key_label.setFixedWidth(_KEY_LABEL_WIDTH)
        key_label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        key_label.setStyleSheet("color: #888888; font-size: 11px;")
        if not self.is_folder_rule:
            key_label.setToolTip("파일명 rule: 씬 파일 이름에서 씬넘버를 추측할 때 사용됩니다.")
        layout.addWidget(key_label)

        self._path_edit = QtWidgets.QLineEdit()
        self._path_edit.setReadOnly(True)
        self._path_edit.setProperty("role", "path")
        self._path_edit.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Maximum)
        layout.addWidget(self._path_edit)

        self._btn_show = _make_button("SHOW")
        self._btn_show.setProperty("role", "show")
        self._btn_show.clicked.connect(lambda: self.show_requested.emit(self._path))
        self._btn_show.setVisible(self.is_folder_rule)
        layout.addWidget(self._btn_show)

        # CREATE / OPEN 은 같은 자리: 폴더가 없으면 CREATE, 있으면 OPEN (_set_action)
        self._btn_action = _make_button("CREATE")
        self._btn_action.clicked.connect(self._on_action_clicked)
        layout.addWidget(self._btn_action)
        self._action = ""
        self._set_action(_ACTION_CREATE)

        self._btn_copy = _make_button("COPY", retain_size=False)
        self._btn_copy.clicked.connect(lambda: self.copy_requested.emit(self._path))
        layout.addWidget(self._btn_copy)

        self._set_state(_STATE_CHECKING if self.is_folder_rule else None)

    def set_path(self, path: str) -> None:
        """경로를 바꿉니다. 폴더 rule 이면 존재 여부 결과가 올 때까지 '확인 중' 상태가 됩니다."""
        self._path = path
        self._path_edit.setText(path)
        self._path_edit.setCursorPosition(0)
        self._path_edit.setToolTip(path)
        if self.is_folder_rule:
            self._set_state(_STATE_CHECKING)

    def mark_checking(self) -> None:
        if self.is_folder_rule:
            self._set_state(_STATE_CHECKING)

    def set_exists(self, exists: bool) -> None:
        self._set_state(_STATE_EXISTS if exists else _STATE_MISSING)

    def set_matched(self, matched: bool) -> None:
        """SOURCE 에서 씬넘버를 추출할 때 이 rule 이 일치했는지 표시합니다 (녹색 배경)."""
        if self._path_edit.property("matched") != matched:
            self._path_edit.setProperty("matched", matched)
            repolish(self._path_edit)

    def _set_action(self, action: str) -> None:
        """CREATE / OPEN 자리의 버튼 종류를 바꿉니다."""
        if action == self._action:
            return
        self._action = action
        is_open = action == _ACTION_OPEN
        self._btn_action.setText("OPEN" if is_open else "CREATE")
        self._btn_action.setToolTip(
            "이 폴더에서 파일을 골라 연결된 프로그램으로 엽니다." if is_open else "이 경로에 폴더를 만듭니다."
        )
        self._btn_action.setProperty("role", action)
        self._btn_action.setVisible(self.is_folder_rule and (is_open or self._can_create))
        repolish(self._btn_action)

    def _on_action_clicked(self) -> None:
        signal = self.open_requested if self._action == _ACTION_OPEN else self.create_requested
        signal.emit(self._path)

    def _set_state(self, state: Optional[str]) -> None:
        # 확인 중에는 버튼 종류(CREATE / OPEN)를 그대로 두고 비활성화만 합니다 (깜빡임 방지).
        if state == _STATE_EXISTS:
            self._set_action(_ACTION_OPEN)
        elif state == _STATE_MISSING:
            self._set_action(_ACTION_CREATE)
        self._btn_show.setEnabled(state == _STATE_EXISTS)
        self._btn_action.setEnabled(state in (_STATE_EXISTS, _STATE_MISSING))
        tooltips = {
            _STATE_CHECKING: "경로 확인 중…",
            _STATE_EXISTS: "폴더가 존재합니다.",
            _STATE_MISSING: "폴더가 없습니다.",
        }
        self._btn_show.setToolTip(tooltips.get(state, ""))
        self._path_edit.setProperty("state", state or "")
        repolish(self._path_edit)


# ──────────────────────────────────────────────
# PATH 섹션 그룹
# ──────────────────────────────────────────────

class PathGroupWidget(QtWidgets.QGroupBox):
    """
    Signals:
        status_message(str, str): 상태바 메시지, 수준 (fxgui_bridge.STATUS_*)
        folder_created(str): CREATE 로 폴더를 만든 경로 (같은 경로를 보여주는 다른 그룹 갱신용)
    """
    status_message = QtCore.Signal(str, str)
    folder_created = QtCore.Signal(str)

    def __init__(self, path_entry: PathEntry, auto_copy: bool = False, parent=None):
        """
        Args:
            path_entry: core.ini_parser.PathEntry
            auto_copy:  CREATE 로 폴더를 만들었을 때 그 경로를 클립보드에 복사할지 여부
        """
        super().__init__(path_entry.title, parent)
        self._entry = path_entry
        self._auto_copy = auto_copy
        self._rows: Dict[str, RuleRow] = {}
        self._build_ui()

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(2)
        for rule_key in self._entry.rules:
            row = RuleRow(rule_key, can_create=self._entry.create_folder_button, parent=self)
            row.copy_requested.connect(self._on_copy)
            row.create_requested.connect(self._on_create)
            row.open_requested.connect(self._on_open)
            row.show_requested.connect(self._on_show)
            layout.addWidget(row)
            self._rows[rule_key] = row

    # ── 퍼블릭 API ─────────────────────────────

    def update_values(self, values: dict, matched_rules: Iterable[str] = ()) -> List[str]:
        """
        씬넘버 값으로 모든 경로를 다시 계산하고, 존재 여부를 확인할 폴더 경로 목록을 반환합니다.

        Args:
            matched_rules: SOURCE 추출 시 일치한 rule 이름 ('PATH_WORK.rule' 형식). 해당 행을 강조합니다.
        """
        matched = set(matched_rules)
        for rule_key, rule in self._entry.rules.items():
            row = self._rows[rule_key]
            row.set_path(resolve_rule(rule, values))
            row.set_matched(f"{self._entry.section_key}.{rule_key}" in matched)
        return self.folder_paths()

    def folder_paths(self) -> List[str]:
        return [row.path for row in self._rows.values() if row.is_folder_rule and row.path]

    def mark_checking(self) -> List[str]:
        """새로고침: 경로는 그대로 두고 '확인 중' 상태로 바꾼 뒤 확인할 경로 목록을 반환합니다."""
        for row in self._rows.values():
            row.mark_checking()
        return self.folder_paths()

    def apply_existence(self, path: str, exists: bool) -> None:
        for row in self._rows.values():
            if row.is_folder_rule and row.path == path:
                row.set_exists(exists)

    # ── 슬롯 ───────────────────────────────────

    def _on_copy(self, path: str):
        QtWidgets.QApplication.clipboard().setText(path)
        self.status_message.emit(f"복사됨: {path}", STATUS_INFO)

    def _on_create(self, path: str):
        answer = QtWidgets.QMessageBox.question(
            self,
            "폴더 생성",
            f"다음 경로에 폴더를 만들까요?\n\n{path}",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No,
        )
        if answer != QtWidgets.QMessageBox.Yes:
            return
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as e:
            self.status_message.emit(f"폴더 생성 실패: {path} ({e.strerror or e})", STATUS_WARNING)
            return

        self.apply_existence(path, True)
        self.folder_created.emit(path)
        if self._auto_copy:
            QtWidgets.QApplication.clipboard().setText(path)
            self.status_message.emit(f"폴더 생성 완료 (경로 복사됨): {path}", STATUS_SUCCESS)
        else:
            self.status_message.emit(f"폴더 생성 완료: {path}", STATUS_SUCCESS)

    def _on_open(self, folder: str):
        """폴더 안의 파일을 하나 골라 연결된 프로그램으로 실행합니다."""
        file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "열 파일 선택", folder, "모든 파일 (*)"
        )
        if not file_path:
            return
        file_path = os.path.normpath(file_path)
        try:
            open_in_file_browser(file_path)
        except OSError as e:
            self.status_message.emit(f"실행 실패: {file_path} ({e.strerror or e})", STATUS_WARNING)
            return
        self.status_message.emit(f"실행: {file_path}", STATUS_INFO)

    def _on_show(self, path: str):
        try:
            open_in_file_browser(path)
        except OSError as e:
            self.status_message.emit(f"열기 실패: {path} ({e.strerror or e})", STATUS_WARNING)
            return
        self.status_message.emit(f"열기: {path}", STATUS_INFO)
