# ddl_scene_finder/ui/path_group_widget.py
"""
PathEntry 하나를 표현하는 접을 수 있는 그룹 위젯.

구조:
  PathGroupWidget (QGroupBox)
  └── 각 rule 키마다 RuleRow 하나
      ├── 키 이름 라벨 (rule, rule_wip, rule_file_name ...)
      ├── 경로 라벨 (resolve된 경로 표시)
      └── 버튼: SHOW / CREATE / COPY
"""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from third_party.fxgui_bridge import QT_BINDING

if QT_BINDING == "PySide6":
    from PySide6 import QtWidgets, QtCore, QtGui
else:
    from PySide2 import QtWidgets, QtCore, QtGui

from core.path_resolver import PathResolver


# ──────────────────────────────────────────────
# 개별 rule 행
# ──────────────────────────────────────────────

class RuleRow(QtWidgets.QWidget):
    """
    rule 한 줄을 표현합니다.
    경로 라벨 + SHOW / CREATE / COPY 버튼 조합.
    """

    copy_requested  = QtCore.Signal(str)   # 경로 복사
    create_requested = QtCore.Signal(str)  # 폴더 생성
    show_requested  = QtCore.Signal(str)   # 탐색기/Finder 열기

    def __init__(self, rule_key: str, show_create: bool, parent=None):
        """
        Args:
            rule_key:    'rule', 'rule_wip', 'rule_file_name' 등
            show_create: create_folder_button 옵션값
        """
        super().__init__(parent)
        self._rule_key = rule_key
        self._show_create = show_create
        self._resolved_path = ""

        self._build_ui()

    def _build_ui(self):
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(2, 1, 2, 1)
        layout.setSpacing(4)

        # 키 이름 라벨
        key_label = QtWidgets.QLabel(self._rule_key)
        key_label.setFixedWidth(80)
        key_label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        key_label.setStyleSheet("color: #888888; font-size: 11px;")
        layout.addWidget(key_label)

        # 경로 표시 라벨
        self._path_label = QtWidgets.QLineEdit("")
        self._path_label.setReadOnly(True)
        self._path_label.setProperty("role", "path")
        self._path_label.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Maximum
        )
        layout.addWidget(self._path_label)
        
        _button_width_padding = 6 # ! 추가

        # ── 버튼 영역 ──────────────────────────
        # SHOW: 경로가 실제 존재할 때만 활성화
        self._btn_show = QtWidgets.QPushButton("SHOW")
        self._btn_show.setFixedWidth(48 + _button_width_padding)
        self._btn_show.setEnabled(False)
        self._btn_show.clicked.connect(lambda: self.show_requested.emit(self._resolved_path))
        layout.addWidget(self._btn_show)

        # CREATE: create_folder_button=yes 이고 경로가 없을 때만 활성화
        # rule_file_name 같은 파일명 규칙에는 표시 안 함
        is_folder_rule = not self._rule_key.startswith("rule_file")
        if self._show_create and is_folder_rule:
            self._btn_create = QtWidgets.QPushButton("CREATE")
            self._btn_create.setFixedWidth(56 + _button_width_padding)
            self._btn_create.setProperty("role", "create")
            self._btn_create.setEnabled(False)
            self._btn_create.clicked.connect(
                lambda: self.create_requested.emit(self._resolved_path)
            )
            layout.addWidget(self._btn_create)
        else:
            self._btn_create = None

        # COPY: 항상 활성화
        self._btn_copy = QtWidgets.QPushButton("COPY")
        self._btn_copy.setFixedWidth(48 + _button_width_padding)
        self._btn_copy.clicked.connect(lambda: self.copy_requested.emit(self._resolved_path))
        layout.addWidget(self._btn_copy)

    def update_path(self, resolved_path: str):
        """경로를 업데이트하고 버튼 활성화 상태를 갱신합니다."""
        self._resolved_path = resolved_path
        self._path_label.setText(resolved_path)
        self._path_label.setToolTip(resolved_path)

        exists = os.path.exists(resolved_path)
        self._btn_show.setEnabled(exists)

        if self._btn_create is not None:
            # 경로가 없을 때만 CREATE 활성화
            self._btn_create.setEnabled(not exists)


# ──────────────────────────────────────────────
# PATH 섹션 전체 그룹
# ──────────────────────────────────────────────

class PathGroupWidget(QtWidgets.QGroupBox):
    """
    PathEntry 하나를 QGroupBox로 감싼 위젯.
    내부에 RuleRow 목록을 보유합니다.
    """

    status_message = QtCore.Signal(str)  # 상태바 메시지 전달용

    def __init__(self, path_entry, auto_copy: bool = False, parent=None):
        """
        Args:
            path_entry: core.ini_parser.PathEntry 인스턴스
            auto_copy:  경로 생성/SET 시 자동으로 클립보드 복사 여부
        """
        super().__init__(path_entry.title, parent)
        self._entry = path_entry
        self._auto_copy = auto_copy
        self._resolver = PathResolver()
        self._rows: dict = {}  # rule_key → RuleRow

        self._build_ui()

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        # layout.setContentsMargins(6, 14, 6, 6)
        layout.setSpacing(2)

        for rule_key in self._entry.rules:
            row = RuleRow(
                rule_key=rule_key,
                show_create=self._entry.create_folder_button,
                parent=self,
            )
            row.copy_requested.connect(self._on_copy)
            row.create_requested.connect(self._on_create)
            row.show_requested.connect(self._on_show)

            layout.addWidget(row)
            self._rows[rule_key] = row

    # ──────────────────────────────────────────
    # 퍼블릭 API
    # ──────────────────────────────────────────

    def refresh(self, values: dict):
        """
        씬넘버 값이 변경될 때 메인 윈도우에서 호출합니다.
        모든 RuleRow의 경로를 재계산합니다.
        """
        for rule_key, rule_str in self._entry.rules.items():
            resolved = self._resolver.resolve(rule_str, values)
            self._rows[rule_key].update_path(resolved)

        if self._auto_copy:
            # auto_copy 옵션: 첫 번째 rule의 경로를 자동 복사
            first_key = next(iter(self._rows))
            first_path = self._rows[first_key]._resolved_path
            self._copy_to_clipboard(first_path)

    # ──────────────────────────────────────────
    # 슬롯
    # ──────────────────────────────────────────

    def _on_copy(self, path: str):
        self._copy_to_clipboard(path)
        self.status_message.emit(f"복사됨: {path}")

    def _on_create(self, path: str):
        success = self._resolver.create_directory(path)
        if success:
            # 생성 후 버튼 상태 갱신
            self._rows[self._get_rule_key_for_path(path)].update_path(path)
            self.status_message.emit(f"폴더 생성 완료: {path}")
        else:
            self.status_message.emit(f"폴더 생성 실패: {path}")

    def _on_show(self, path: str):
        """OS 기본 파일 탐색기로 경로를 엽니다."""
        if not os.path.exists(path):
            self.status_message.emit(f"경로가 존재하지 않습니다: {path}")
            return
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.run(["open", path])
        else:
            subprocess.run(["xdg-open", path])
        self.status_message.emit(f"열기: {path}")

    # ──────────────────────────────────────────
    # 내부 헬퍼
    # ──────────────────────────────────────────

    def _copy_to_clipboard(self, text: str):
        QtWidgets.QApplication.clipboard().setText(text)

    def _get_rule_key_for_path(self, path: str) -> str:
        """현재 resolved_path가 일치하는 rule_key를 찾습니다."""
        for key, row in self._rows.items():
            if row._resolved_path == path:
                return key
        return ""
