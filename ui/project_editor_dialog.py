# ddl_scene_finder/ui/project_editor_dialog.py
"""
프로젝트 목록 / 프로젝트 ini 편집 창. Settings, DCC 목록 창과 별개의 창입니다.

  ┌ 프로젝트 ─────┐ ┌ 설정 ──────────────────────────────────────────────────┐
  │ TV판 (proj01) │ │ 표시 이름 [프로젝트 TV판 ]   CREATE 후 경로 복사 [전역 ▼] │
  │ project01_MV  │ └────────────────────────────────────────────────────────┘
  │               │ ┌ 씬넘버 필드 [RULE] ─────────────────────────────────────┐
  │ [새로 만들기] │ │ 이름 | 타입 | 기본값 | 값                    [추가] ... │
  │ [복제]        │ └────────────────────────────────────────────────────────┘
  │ [이름 바꾸기] │ ┌ 경로 섹션 ─────────────────────────────────────────────┐
  │ [삭제]        │ │ 기본 작업     │ 섹션 키 [PATH_WORK] 제목 [기본 작업]     │
  │               │ │ ABC (숨김)    │ ☑ 툴에 표시  ☑ CREATE 버튼             │
  │               │ │ [추가][복제]..│ rule 키 | rule              [추가] ... │
  └───────────────┘ └────────────────────────────────────────────────────────┘
  [폴더 열기] [ini 직접 열기] [ini 작성 가이드]                [저장] [닫기]

- 프로젝트 목록은 '표시 이름  (파일 이름)' 으로 표시합니다 (표시 이름이 없으면 파일 이름만). 저장하면 갱신됩니다.
- 'ini 작성 가이드' 는 docs/ini_guide.md 를 별도 창(IniGuideDialog)으로 보여줍니다.
- 경로 섹션 목록 순서 = 화면 표시 순서(category). '툴에 표시' 를 끄면 ini 에는 남지만 표시하지 않습니다.
  (fxgui light 테마에서 목록 항목 체크 표시가 보이지 않아 목록 체크박스 대신 상세 패널 체크박스를 씁니다.)
- 저장하면 configparser 로 다시 쓰므로 ini 의 주석은 사라집니다.
- 저장하지 않은 변경이 있으면 다른 프로젝트로 옮기거나 닫을 때 저장 여부를 묻습니다.
- 삭제는 휴지통으로 보냅니다 (Windows).

창을 닫은 뒤 MainWindow 는 프로젝트 목록과 현재 프로젝트를 다시 읽습니다.
renamed (이전 파일명 → 새 파일명) 로 이름 바꾼 프로젝트를 이어서 선택할 수 있습니다.
"""

from __future__ import annotations

import os
import shutil
from typing import Dict, Optional, Tuple

from third_party.fxgui_bridge import QtCore, QtGui, QtWidgets
from core.app_settings import INI_GUIDE_PATH
from core.ini_parser import FIELD_TYPE_NUMBER, FIELD_TYPE_STRING, find_ini_files, project_display_label
from core.project_document import (
    DEFAULT_KIND_DEFAULT,
    DEFAULT_KIND_FIXED,
    DEFAULT_KIND_NONE,
    FieldDef,
    PathSectionDef,
    ProjectDocument,
    delete_project_file,
    load_project_document,
    new_project_document,
    project_name,
    project_path,
    save_project_document,
    validate_project_name,
)
from ui.path_group_widget import open_in_file_browser

# CREATE 후 경로 복사: 콤보 데이터 ↔ ProjectDocument.auto_copy (None = 전역 설정 따름)
_AUTO_COPY_CHOICES = (("", "전역 설정 따름"), ("yes", "복사함"), ("no", "복사 안 함"))
_AUTO_COPY_TO_DATA = {None: "", True: "yes", False: "no"}
_DATA_TO_AUTO_COPY = {v: k for k, v in _AUTO_COPY_TO_DATA.items()}

_TYPE_CHOICES = ((FIELD_TYPE_NUMBER, "숫자"), (FIELD_TYPE_STRING, "문자"))
_KIND_CHOICES = (
    (DEFAULT_KIND_NONE, "없음 (0 / 빈 값)"),
    (DEFAULT_KIND_DEFAULT, "기본값 (수정 가능)"),
    (DEFAULT_KIND_FIXED, "고정값 (표시만)"),
)
_FIELD_COL_NAME, _FIELD_COL_TYPE, _FIELD_COL_KIND, _FIELD_COL_VALUE = range(4)
_FIELD_HEADERS = ("이름", "타입", "기본값", "값")
_FIELD_HEADER_TIPS = (
    "rule 에서 {이름:000} 으로 참조합니다. 영문자와 _ 만.\n"
    "xxx_range_start / xxx_range_end 쌍은 범위로 묶여 표시됩니다.",
    "숫자: {이름:000} 처럼 자릿수 지정 / 문자: {이름:a}",
    "없음: 숫자 0, 문자 빈 값\n기본값: 시작 / 프로젝트 전환 시 이 값 (수정 가능)\n고정값: 항상 이 값 (수정 / 복사 불가)",
    "기본값 / 고정값일 때의 값",
)
_RULE_COL_KEY, _RULE_COL_RULE = range(2)
_HIDDEN_PATH_BRUSH = QtGui.QBrush(QtGui.QColor(128, 128, 128))
_RULE_HEADER_TIPS = (
    "rule 로 시작하는 키 (rule, rule_wip ...).\nname 으로 끝나면 (rule_file_name) 파일 이름 rule 입니다.",
    "{name:000} 자릿수 / {name:a} 문자열 / {name?:a} 비면 생략 / {*} 와일드카드",
)


def _side_buttons(entries) -> QtWidgets.QVBoxLayout:
    """(텍스트, 슬롯) 목록으로 세로 버튼 열을 만듭니다."""
    column = QtWidgets.QVBoxLayout()
    column.setSpacing(3)
    for text, slot in entries:
        button = QtWidgets.QPushButton(text)
        button.clicked.connect(slot)
        column.addWidget(button)
    column.addStretch()
    return column


def _row_move_entries(add, duplicate, remove, move) -> list:
    entries = [("추가", add)]
    if duplicate is not None:
        entries.append(("복제", duplicate))
    entries += [("삭제", remove), ("▲ 위로", lambda: move(-1)), ("▼ 아래로", lambda: move(1))]
    return entries


def _combo(choices, data) -> QtWidgets.QComboBox:
    combo = QtWidgets.QComboBox()
    for value, label in choices:
        combo.addItem(label, userData=value)
    index = combo.findData(data)
    combo.setCurrentIndex(max(index, 0))
    return combo


def _item_text(table: QtWidgets.QTableWidget, row: int, column: int) -> str:
    item = table.item(row, column)
    return item.text().strip() if item else ""


class IniGuideDialog(QtWidgets.QDialog):
    """ini 작성 가이드(docs/ini_guide.md)를 보여주는 창. 편집 창을 띄운 채로 같이 볼 수 있습니다 (모달 아님)."""

    def __init__(self, guide_path: str = INI_GUIDE_PATH, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ini 작성 가이드")
        self.resize(760, 720)
        layout = QtWidgets.QVBoxLayout(self)

        browser = QtWidgets.QTextBrowser()
        browser.setOpenExternalLinks(True)
        try:
            with open(guide_path, encoding="utf-8") as f:
                browser.setMarkdown(f.read())
        except OSError as e:
            browser.setPlainText(f"가이드 파일을 열 수 없습니다.\n{guide_path}\n{e}")
        layout.addWidget(browser, stretch=1)

        buttons = QtWidgets.QHBoxLayout()
        open_btn = QtWidgets.QPushButton("파일로 열기")
        open_btn.setToolTip(guide_path)
        open_btn.setEnabled(os.path.isfile(guide_path))
        open_btn.clicked.connect(lambda: self._open_file(guide_path))
        close_btn = QtWidgets.QPushButton("닫기")
        close_btn.clicked.connect(self.close)
        buttons.addWidget(open_btn)
        buttons.addStretch()
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

    def _open_file(self, path: str) -> None:
        try:
            open_in_file_browser(path)
        except OSError as e:  # .md 에 연결된 프로그램이 없을 때 등
            QtWidgets.QMessageBox.warning(self, "열기 실패", f"{path}\n{e}")


class ProjectEditorDialog(QtWidgets.QDialog):
    """
    Attributes:
        renamed: 이 창에서 이름을 바꾼 프로젝트 (이전 파일명 → 새 파일명)
    """

    def __init__(self, projects_dir: str, select_key: Optional[str] = None, parent=None):
        super().__init__(parent)
        self._dir = projects_dir
        self._current_path: Optional[str] = None
        self._doc: Optional[ProjectDocument] = None
        self._path_index = -1        # 경로 섹션 목록에서 상세 패널이 보여주는 행
        self._loading = False        # 위젯을 채우는 중에는 변경 표시를 하지 않음
        self._dirty = False
        self.renamed: Dict[str, str] = {}
        self._guide_dialog: Optional[IniGuideDialog] = None

        self.setWindowTitle("프로젝트 편집")
        self.setMinimumSize(980, 640)
        self.resize(1040, 760)
        self._build_ui()
        self._refresh_project_list(select_key)

    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 10)
        layout.setSpacing(10)

        body = QtWidgets.QHBoxLayout()
        body.addWidget(self._build_project_group())
        self._editor = QtWidgets.QWidget()
        editor_layout = QtWidgets.QVBoxLayout(self._editor)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.addWidget(self._build_settings_group())
        editor_layout.addWidget(self._build_fields_group(), stretch=1)
        editor_layout.addWidget(self._build_paths_group(), stretch=1)
        body.addWidget(self._editor, stretch=1)
        layout.addLayout(body, stretch=1)

        bottom = QtWidgets.QHBoxLayout()
        open_dir_btn = QtWidgets.QPushButton("폴더 열기")
        open_dir_btn.setToolTip(self._dir)
        open_dir_btn.clicked.connect(lambda: self._open(self._dir))
        self._open_file_btn = QtWidgets.QPushButton("ini 직접 열기")
        self._open_file_btn.clicked.connect(lambda: self._open(self._current_path))
        guide_btn = QtWidgets.QPushButton("ini 작성 가이드")
        guide_btn.setToolTip("프로젝트 ini 의 섹션 / 키 / rule 토큰 작성법")
        guide_btn.clicked.connect(self._show_ini_guide)
        self._status_label = QtWidgets.QLabel()
        bottom.addWidget(open_dir_btn)
        bottom.addWidget(self._open_file_btn)
        bottom.addWidget(guide_btn)
        bottom.addWidget(self._status_label, stretch=1)
        self._save_btn = QtWidgets.QPushButton("저장")
        self._save_btn.setDefault(True)
        self._save_btn.clicked.connect(self._save_current)
        close_btn = QtWidgets.QPushButton("닫기")
        close_btn.clicked.connect(self.reject)
        bottom.addWidget(self._save_btn)
        bottom.addWidget(close_btn)
        layout.addLayout(bottom)

    def _build_project_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("프로젝트")
        group.setFixedWidth(240)  # '표시 이름  (파일 이름)' 이 들어가도록
        column = QtWidgets.QVBoxLayout(group)
        self._project_list = QtWidgets.QListWidget()
        self._project_list.currentItemChanged.connect(self._on_project_selected)
        column.addWidget(self._project_list, stretch=1)
        for text, slot in (
            ("새로 만들기", self._new_project),
            ("복제", self._duplicate_project),
            ("이름 바꾸기", self._rename_project),
            ("삭제", self._delete_project),
        ):
            button = QtWidgets.QPushButton(text)
            button.clicked.connect(slot)
            column.addWidget(button)
        return group

    def _build_settings_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("설정")
        form = QtWidgets.QFormLayout(group)
        self._title_edit = QtWidgets.QLineEdit()
        self._title_edit.setPlaceholderText("비우면 파일 이름")
        self._title_edit.textEdited.connect(self._mark_dirty)
        self._auto_copy_combo = _combo(_AUTO_COPY_CHOICES, "")
        self._auto_copy_combo.setToolTip("CREATE 로 폴더를 만들었을 때 그 경로를 클립보드에 복사할지")
        self._auto_copy_combo.currentIndexChanged.connect(self._mark_dirty)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._title_edit, stretch=1)
        row.addWidget(QtWidgets.QLabel("CREATE 후 경로 복사:"))
        row.addWidget(self._auto_copy_combo)
        form.addRow("표시 이름:", row)
        return group

    def _build_fields_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("씬넘버 필드 [RULE] (위에서부터 표시)")
        row = QtWidgets.QHBoxLayout(group)
        table = self._fields_table = QtWidgets.QTableWidget(0, len(_FIELD_HEADERS))
        for column, (text, tip) in enumerate(zip(_FIELD_HEADERS, _FIELD_HEADER_TIPS)):
            item = QtWidgets.QTableWidgetItem(text)
            item.setToolTip(tip)
            table.setHorizontalHeaderItem(column, item)
        header = table.horizontalHeader()
        header.setSectionResizeMode(_FIELD_COL_NAME, QtWidgets.QHeaderView.Stretch)
        header.setSectionResizeMode(_FIELD_COL_TYPE, QtWidgets.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(_FIELD_COL_KIND, QtWidgets.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(_FIELD_COL_VALUE, QtWidgets.QHeaderView.Stretch)
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        table.itemChanged.connect(self._mark_dirty)
        row.addWidget(table, stretch=1)
        row.addLayout(_side_buttons(_row_move_entries(
            self._add_field, None, self._remove_field, self._move_field,
        )))
        return group

    def _build_paths_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("경로 섹션 (순서 = 표시 순서)")
        row = QtWidgets.QHBoxLayout(group)

        left = QtWidgets.QVBoxLayout()
        self._path_list = QtWidgets.QListWidget()
        self._path_list.setFixedWidth(190)
        self._path_list.currentRowChanged.connect(self._on_path_selected)
        left.addWidget(self._path_list, stretch=1)
        buttons = QtWidgets.QGridLayout()
        for index, (text, slot) in enumerate(_row_move_entries(
            self._add_path, self._duplicate_path, self._remove_path, self._move_path,
        )):
            button = QtWidgets.QPushButton(text)
            button.clicked.connect(slot)
            buttons.addWidget(button, index // 2, index % 2)
        left.addLayout(buttons)
        row.addLayout(left)

        self._path_detail = QtWidgets.QWidget()
        detail = QtWidgets.QVBoxLayout(self._path_detail)
        detail.setContentsMargins(6, 0, 0, 0)
        head = QtWidgets.QHBoxLayout()
        self._path_key_edit = QtWidgets.QLineEdit()
        self._path_key_edit.setToolTip("ini 섹션 이름 (예: PATH_WORK). 영문자 / 숫자 / _ / -")
        self._path_title_edit = QtWidgets.QLineEdit()
        self._path_title_edit.setPlaceholderText("비우면 섹션 키")
        self._path_enabled_check = QtWidgets.QCheckBox("툴에 표시")
        self._path_enabled_check.setToolTip("끄면 ini 에는 남기고 툴에는 표시하지 않습니다 (category 에서 제외).")
        self._path_enabled_check.toggled.connect(self._on_path_header_edited)
        self._path_create_check = QtWidgets.QCheckBox("CREATE 버튼")
        self._path_create_check.setToolTip("폴더가 없을 때 만들 수 있는 CREATE 버튼을 표시합니다.")
        for edit in (self._path_key_edit, self._path_title_edit):
            edit.textEdited.connect(self._on_path_header_edited)
        self._path_create_check.toggled.connect(self._mark_dirty)
        head.addWidget(QtWidgets.QLabel("섹션 키"))
        head.addWidget(self._path_key_edit, stretch=1)
        head.addWidget(QtWidgets.QLabel("제목"))
        head.addWidget(self._path_title_edit, stretch=1)
        head.addWidget(self._path_enabled_check)
        head.addWidget(self._path_create_check)
        detail.addLayout(head)

        rules_row = QtWidgets.QHBoxLayout()
        table = self._rules_table = QtWidgets.QTableWidget(0, 2)
        for column, (text, tip) in enumerate(zip(("rule 키", "rule"), _RULE_HEADER_TIPS)):
            item = QtWidgets.QTableWidgetItem(text)
            item.setToolTip(tip)
            table.setHorizontalHeaderItem(column, item)
        table.horizontalHeader().setSectionResizeMode(_RULE_COL_KEY, QtWidgets.QHeaderView.Interactive)
        table.horizontalHeader().setSectionResizeMode(_RULE_COL_RULE, QtWidgets.QHeaderView.Stretch)
        table.setColumnWidth(_RULE_COL_KEY, 120)
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        table.itemChanged.connect(self._mark_dirty)
        rules_row.addWidget(table, stretch=1)
        rules_row.addLayout(_side_buttons(_row_move_entries(
            self._add_rule, None, self._remove_rule, self._move_rule,
        )))
        detail.addLayout(rules_row, stretch=1)
        row.addWidget(self._path_detail, stretch=1)
        return group

    # ──────────────────────────────────────────
    # 프로젝트 목록
    # ──────────────────────────────────────────

    def _refresh_project_list(self, select_key: Optional[str] = None) -> None:
        """폴더의 ini 목록으로 다시 채우고 select_key(파일명) 를 선택합니다."""
        with QtCore.QSignalBlocker(self._project_list):
            self._project_list.clear()
            for path in find_ini_files(self._dir):
                item = QtWidgets.QListWidgetItem(project_display_label(path))
                item.setData(QtCore.Qt.UserRole, path)
                item.setToolTip(path)
                self._project_list.addItem(item)
        target = 0
        for row in range(self._project_list.count()):
            if os.path.basename(self._project_list.item(row).data(QtCore.Qt.UserRole)) == select_key:
                target = row
        if self._project_list.count():
            with QtCore.QSignalBlocker(self._project_list):
                self._project_list.setCurrentRow(target)
            self._load_project(self._project_list.item(target).data(QtCore.Qt.UserRole))
        else:
            self._load_project(None)

    def _on_project_selected(self, current, previous) -> None:
        if current is None:
            return
        path = current.data(QtCore.Qt.UserRole)
        if path == self._current_path:
            return
        if not self._confirm_discard():
            with QtCore.QSignalBlocker(self._project_list):
                self._project_list.setCurrentItem(previous)
            return
        self._load_project(path)

    def _confirm_discard(self) -> bool:
        """저장하지 않은 변경이 있으면 저장 / 버리기 / 취소를 묻습니다. 계속해도 되면 True."""
        if not self._dirty:
            return True
        answer = QtWidgets.QMessageBox.question(
            self, "저장하지 않은 변경",
            f"'{project_name(self._current_path)}' 의 변경 사항을 저장할까요?",
            QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel,
            QtWidgets.QMessageBox.Save,
        )
        if answer == QtWidgets.QMessageBox.Save:
            return self._save_current()
        return answer == QtWidgets.QMessageBox.Discard

    def _ask_project_name(self, title: str, label: str, initial: str) -> Optional[str]:
        """새 프로젝트 이름을 묻습니다. 잘못된 이름 / 이미 있는 이름이면 다시 묻고, 취소하면 None."""
        name = initial
        while True:
            name, ok = QtWidgets.QInputDialog.getText(self, title, label, text=name)
            if not ok:
                return None
            name = name.strip()
            error = validate_project_name(name)
            if error is None and os.path.exists(project_path(self._dir, name)):
                error = f"'{name}' 프로젝트가 이미 있습니다."
            if error is None:
                return name
            QtWidgets.QMessageBox.warning(self, title, error)

    def _unique_name(self, base: str) -> str:
        name, index = base, 2
        while os.path.exists(project_path(self._dir, name)):
            name, index = f"{base}_{index}", index + 1
        return name

    def _new_project(self) -> None:
        if not self._confirm_discard():
            return
        name = self._ask_project_name("새 프로젝트", "프로젝트 이름 (파일 이름):", self._unique_name("new_project"))
        if name is None:
            return
        path = project_path(self._dir, name)
        if self._write(new_project_document(title=name), path):
            self._dirty = False
            self._refresh_project_list(os.path.basename(path))

    def _duplicate_project(self) -> None:
        if self._current_path is None or not self._confirm_discard():
            return
        source = self._current_path
        name = self._ask_project_name("프로젝트 복제", "새 프로젝트 이름:", self._unique_name(f"{project_name(source)}_copy"))
        if name is None:
            return
        target = project_path(self._dir, name)
        try:
            shutil.copy2(source, target)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "복제 실패", f"{target}\n{e}")
            return
        self._dirty = False
        self._refresh_project_list(os.path.basename(target))

    def _rename_project(self) -> None:
        if self._current_path is None or not self._confirm_discard():
            return
        source = self._current_path
        name = self._ask_project_name("이름 바꾸기", "새 이름:", project_name(source))
        if name is None or name == project_name(source):
            return
        target = project_path(self._dir, name)
        try:
            os.rename(source, target)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "이름 바꾸기 실패", f"{target}\n{e}")
            return
        self._record_rename(os.path.basename(source), os.path.basename(target))
        self._dirty = False
        self._refresh_project_list(os.path.basename(target))

    def _record_rename(self, old: str, new: str) -> None:
        """A→B→C 처럼 여러 번 바꿔도 원래 이름 → 최종 이름으로 기록합니다."""
        original = next((k for k, v in self.renamed.items() if v == old), old)
        if original == new:
            self.renamed.pop(original, None)
        else:
            self.renamed[original] = new

    def _delete_project(self) -> None:
        if self._current_path is None:
            return
        path = self._current_path
        answer = QtWidgets.QMessageBox.question(
            self, "프로젝트 삭제",
            f"'{project_name(path)}' 프로젝트를 삭제할까요?\n(휴지통으로 이동합니다)\n\n{path}",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No,
        )
        if answer != QtWidgets.QMessageBox.Yes:
            return
        try:
            delete_project_file(path)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "삭제 실패", f"{path}\n{e}")
            return
        self._dirty = False
        self._current_path = None
        self._refresh_project_list()

    # ──────────────────────────────────────────
    # 프로젝트 ↔ 위젯
    # ──────────────────────────────────────────

    def _load_project(self, path: Optional[str]) -> None:
        doc = None
        if path:
            try:
                doc = load_project_document(path)
            except Exception as e:  # 깨진 ini
                QtWidgets.QMessageBox.warning(
                    self, "ini 읽기 실패", f"{path}\n{e}\n\n'ini 직접 열기' 로 고쳐 주세요."
                )
        self._current_path = path
        self._doc = doc
        self._editor.setEnabled(doc is not None)
        self._save_btn.setEnabled(doc is not None)
        self._open_file_btn.setEnabled(path is not None)
        self._fill_widgets(doc or ProjectDocument())
        self._dirty = False
        self._update_status()

    def _fill_widgets(self, doc: ProjectDocument) -> None:
        self._loading = True
        try:
            self._title_edit.setText(doc.title)
            self._auto_copy_combo.setCurrentIndex(
                max(self._auto_copy_combo.findData(_AUTO_COPY_TO_DATA[doc.auto_copy]), 0)
            )
            self._fields_table.setRowCount(0)
            for fdef in doc.fields:
                self._insert_field_row(self._fields_table.rowCount(), fdef)
            self._path_index = -1
            self._path_list.clear()
            for pdef in doc.paths:
                self._path_list.addItem(self._make_path_item(pdef))
        finally:
            self._loading = False
        first_row = 0 if doc.paths else -1
        self._path_list.setCurrentRow(first_row)
        if self._path_index != first_row:
            self._on_path_selected(first_row)

    def _collect_document(self) -> ProjectDocument:
        """위젯 값을 모아 ProjectDocument 로. (읽어 온 문서의 모르는 키 / 섹션은 그대로 유지)"""
        self._commit_path_detail()
        doc = self._doc.copy()
        doc.title = self._title_edit.text().strip()
        doc.auto_copy = _DATA_TO_AUTO_COPY.get(self._auto_copy_combo.currentData())
        doc.fields = [self._field_row(row) for row in range(self._fields_table.rowCount())]
        return doc

    def _save_current(self) -> bool:
        if self._doc is None or self._current_path is None:
            return False
        doc = self._collect_document()
        errors, warnings = doc.validate()
        if errors:
            QtWidgets.QMessageBox.warning(
                self, "저장할 수 없음", "잘못된 항목을 고쳐 주세요.\n\n" + "\n".join(errors)
            )
            return False
        if warnings:
            answer = QtWidgets.QMessageBox.question(
                self, "확인", "다음 항목을 확인해 주세요. 그래도 저장할까요?\n\n" + "\n".join(warnings),
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No,
            )
            if answer != QtWidgets.QMessageBox.Yes:
                return False
        if not self._write(doc, self._current_path):
            return False
        self._doc = doc
        self._dirty = False
        self._update_status("저장했습니다.")
        self._refresh_project_label(self._current_path)
        return True

    def _refresh_project_label(self, path: str) -> None:
        """저장 후 표시 이름이 바뀌었을 수 있으므로 목록 항목 글자를 다시 씁니다."""
        for row in range(self._project_list.count()):
            item = self._project_list.item(row)
            if item.data(QtCore.Qt.UserRole) == path:
                item.setText(project_display_label(path))

    def _write(self, doc: ProjectDocument, path: str) -> bool:
        try:
            save_project_document(doc, path)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "저장 실패", f"{path}\n{e}")
            return False
        return True

    def _mark_dirty(self, *_) -> None:
        if self._loading or self._doc is None:
            return
        self._dirty = True
        self._update_status()

    def _update_status(self, message: str = "") -> None:
        if self._dirty:
            message = "● 저장하지 않은 변경이 있습니다."
        self._status_label.setText(message)
        name = project_name(self._current_path) if self._current_path else ""
        self.setWindowTitle(f"프로젝트 편집 - {name}{' *' if self._dirty else ''}" if name else "프로젝트 편집")

    # ──────────────────────────────────────────
    # 씬넘버 필드 표
    # ──────────────────────────────────────────

    def _insert_field_row(self, row: int, fdef: FieldDef) -> None:
        table = self._fields_table
        with QtCore.QSignalBlocker(table):
            table.insertRow(row)
            table.setItem(row, _FIELD_COL_NAME, QtWidgets.QTableWidgetItem(fdef.name))
            table.setItem(row, _FIELD_COL_VALUE, QtWidgets.QTableWidgetItem(fdef.value))
            type_combo = _combo(_TYPE_CHOICES, fdef.type)
            kind_combo = _combo(_KIND_CHOICES, fdef.kind)
            type_combo.currentIndexChanged.connect(self._mark_dirty)
            kind_combo.currentIndexChanged.connect(self._on_field_kind_changed)
            table.setCellWidget(row, _FIELD_COL_TYPE, type_combo)
            table.setCellWidget(row, _FIELD_COL_KIND, kind_combo)
        self._update_value_cell(row)

    def _field_row(self, row: int) -> FieldDef:
        table = self._fields_table
        return FieldDef(
            name=_item_text(table, row, _FIELD_COL_NAME),
            type=table.cellWidget(row, _FIELD_COL_TYPE).currentData(),
            kind=table.cellWidget(row, _FIELD_COL_KIND).currentData(),
            value=_item_text(table, row, _FIELD_COL_VALUE),
        )

    def _on_field_kind_changed(self, *_) -> None:
        for row in range(self._fields_table.rowCount()):
            self._update_value_cell(row)
        self._mark_dirty()

    def _update_value_cell(self, row: int) -> None:
        """기본값 종류가 '없음' 이면 값 칸은 편집할 수 없게 합니다."""
        table = self._fields_table
        item = table.item(row, _FIELD_COL_VALUE)
        has_value = table.cellWidget(row, _FIELD_COL_KIND).currentData() != DEFAULT_KIND_NONE
        flags = QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled
        with QtCore.QSignalBlocker(table):
            item.setFlags(flags | QtCore.Qt.ItemIsEditable if has_value else flags)

    def _add_field(self) -> None:
        table = self._fields_table
        row = table.currentRow() + 1 if table.currentRow() >= 0 else table.rowCount()
        names = {self._field_row(r).name for r in range(table.rowCount())}
        name, index = "field", 2
        while name in names:
            name, index = f"field_{index}", index + 1
        self._insert_field_row(row, FieldDef(name))
        table.setCurrentCell(row, _FIELD_COL_NAME)
        table.editItem(table.item(row, _FIELD_COL_NAME))
        self._mark_dirty()

    def _remove_field(self) -> None:
        table = self._fields_table
        row = table.currentRow()
        if row < 0:
            return
        table.removeRow(row)
        if table.rowCount():
            table.setCurrentCell(min(row, table.rowCount() - 1), _FIELD_COL_NAME)
        self._mark_dirty()

    def _move_field(self, offset: int) -> None:
        table = self._fields_table
        row, target = table.currentRow(), table.currentRow() + offset
        if row < 0 or not 0 <= target < table.rowCount():
            return
        fdef = self._field_row(row)
        table.removeRow(row)
        self._insert_field_row(target, fdef)
        table.setCurrentCell(target, _FIELD_COL_NAME)
        self._mark_dirty()

    # ──────────────────────────────────────────
    # 경로 섹션
    # ──────────────────────────────────────────

    @staticmethod
    def _path_label(pdef: PathSectionDef) -> str:
        return f"{pdef.title}  ({pdef.key})" if pdef.title and pdef.title != pdef.key else pdef.key

    def _make_path_item(self, pdef: PathSectionDef) -> QtWidgets.QListWidgetItem:
        item = QtWidgets.QListWidgetItem()
        self._update_path_item(item, pdef)
        return item

    def _update_path_item(self, item: QtWidgets.QListWidgetItem, pdef: PathSectionDef) -> None:
        """목록 표시: '제목 (키)', 숨긴 섹션은 회색 + (숨김)."""
        label = self._path_label(pdef)
        item.setText(label if pdef.enabled else f"{label}  (숨김)")
        item.setForeground(QtGui.QBrush() if pdef.enabled else _HIDDEN_PATH_BRUSH)
        item.setToolTip("" if pdef.enabled else "툴에 표시하지 않는 섹션 (ini 에는 남아 있음)")

    def _on_path_selected(self, row: int) -> None:
        self._commit_path_detail()
        self._path_index = row
        self._show_path_detail(self._doc.paths[row] if self._doc and 0 <= row < len(self._doc.paths) else None)

    def _show_path_detail(self, pdef: Optional[PathSectionDef]) -> None:
        self._path_detail.setEnabled(pdef is not None)
        pdef = pdef or PathSectionDef(key="")
        self._loading, previous = True, self._loading
        try:
            self._path_key_edit.setText(pdef.key)
            self._path_title_edit.setText(pdef.title)
            self._path_enabled_check.setChecked(pdef.enabled)
            self._path_create_check.setChecked(pdef.create_folder)
            self._rules_table.setRowCount(0)
            for rule_key, rule in pdef.rules:
                self._insert_rule_row(self._rules_table.rowCount(), rule_key, rule)
        finally:
            self._loading = previous

    def _commit_path_detail(self) -> None:
        """상세 패널의 값을 현재 경로 섹션(self._doc.paths[self._path_index]) 에 반영합니다."""
        if self._doc is None or not 0 <= self._path_index < len(self._doc.paths):
            return
        pdef = self._doc.paths[self._path_index]
        pdef.key = self._path_key_edit.text().strip()
        pdef.title = self._path_title_edit.text().strip()
        pdef.enabled = self._path_enabled_check.isChecked()
        pdef.create_folder = self._path_create_check.isChecked()
        table = self._rules_table
        pdef.rules = [
            (_item_text(table, row, _RULE_COL_KEY), _item_text(table, row, _RULE_COL_RULE))
            for row in range(table.rowCount())
        ]

    def _on_path_header_edited(self, *_) -> None:
        """섹션 키 / 제목 / 표시 여부를 고치면 목록 표시도 바로 바꿉니다."""
        item = self._path_list.item(self._path_index)
        if item is not None and not self._loading:
            preview = PathSectionDef(
                self._path_key_edit.text().strip(),
                self._path_title_edit.text().strip(),
                enabled=self._path_enabled_check.isChecked(),
            )
            self._update_path_item(item, preview)
        self._mark_dirty()

    def _rebuild_path_list(self, select_row: int) -> None:
        self._loading, previous = True, self._loading
        try:
            with QtCore.QSignalBlocker(self._path_list):
                self._path_list.clear()
                for pdef in self._doc.paths:
                    self._path_list.addItem(self._make_path_item(pdef))
            self._path_index = -1
        finally:
            self._loading = previous
        self._path_list.setCurrentRow(select_row)
        if self._path_index != select_row:  # 현재 행이 그대로라 시그널이 안 온 경우
            self._on_path_selected(select_row)
        self._mark_dirty()

    def _unique_section_key(self, base: str) -> str:
        keys = {p.key.upper() for p in self._doc.paths}
        key, index = base, 2
        while key.upper() in keys:
            key, index = f"{base}_{index}", index + 1
        return key

    def _add_path(self) -> None:
        if self._doc is None:
            return
        self._commit_path_detail()
        row = self._path_index + 1 if self._path_index >= 0 else len(self._doc.paths)
        key = self._unique_section_key("PATH_NEW")
        self._doc.paths.insert(row, PathSectionDef(key=key, title="새 경로", rules=[("rule", "")]))
        self._rebuild_path_list(row)
        self._path_key_edit.setFocus()
        self._path_key_edit.selectAll()

    def _duplicate_path(self) -> None:
        if self._doc is None or self._path_index < 0:
            return
        self._commit_path_detail()
        source = self._doc.paths[self._path_index]
        clone = PathSectionDef(
            key=self._unique_section_key(f"{source.key}_COPY"),
            title=f"{source.title} 복사" if source.title else "",
            enabled=source.enabled,
            create_folder=source.create_folder,
            rules=list(source.rules),
            extra_options=dict(source.extra_options),
        )
        self._doc.paths.insert(self._path_index + 1, clone)
        self._rebuild_path_list(self._path_index + 1)

    def _remove_path(self) -> None:
        if self._doc is None or self._path_index < 0:
            return
        row = self._path_index
        self._path_index = -1  # 지우는 섹션에는 상세 패널 값을 반영하지 않음
        del self._doc.paths[row]
        self._rebuild_path_list(min(row, len(self._doc.paths) - 1))

    def _move_path(self, offset: int) -> None:
        if self._doc is None:
            return
        row, target = self._path_index, self._path_index + offset
        if row < 0 or not 0 <= target < len(self._doc.paths):
            return
        self._commit_path_detail()
        paths = self._doc.paths
        paths[row], paths[target] = paths[target], paths[row]
        self._rebuild_path_list(target)

    # ── rule 표 ─────────────────────────────────

    def _insert_rule_row(self, row: int, key: str, rule: str) -> None:
        table = self._rules_table
        with QtCore.QSignalBlocker(table):
            table.insertRow(row)
            table.setItem(row, _RULE_COL_KEY, QtWidgets.QTableWidgetItem(key))
            table.setItem(row, _RULE_COL_RULE, QtWidgets.QTableWidgetItem(rule))

    def _rule_row(self, row: int) -> Tuple[str, str]:
        return _item_text(self._rules_table, row, _RULE_COL_KEY), _item_text(self._rules_table, row, _RULE_COL_RULE)

    def _add_rule(self) -> None:
        table = self._rules_table
        keys = {self._rule_row(r)[0] for r in range(table.rowCount())}
        key = "rule" if "rule" not in keys else "rule_new"
        index = 2
        while key in keys:
            key, index = f"rule_new{index}", index + 1
        row = table.rowCount()
        self._insert_rule_row(row, key, "")
        table.setCurrentCell(row, _RULE_COL_RULE)
        table.editItem(table.item(row, _RULE_COL_RULE))
        self._mark_dirty()

    def _remove_rule(self) -> None:
        table = self._rules_table
        row = table.currentRow()
        if row < 0:
            return
        table.removeRow(row)
        self._mark_dirty()

    def _move_rule(self, offset: int) -> None:
        table = self._rules_table
        row, target = table.currentRow(), table.currentRow() + offset
        if row < 0 or not 0 <= target < table.rowCount():
            return
        values = self._rule_row(row)
        table.removeRow(row)
        self._insert_rule_row(target, *values)
        table.setCurrentCell(target, table.currentColumn() if table.currentColumn() >= 0 else _RULE_COL_KEY)
        self._mark_dirty()

    # ──────────────────────────────────────────
    # 기타
    # ──────────────────────────────────────────

    def _open(self, path: Optional[str]) -> None:
        if not path:
            return
        try:
            open_in_file_browser(path)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "열기 실패", f"{path}\n{e}")

    def _show_ini_guide(self) -> None:
        if self._guide_dialog is None:
            self._guide_dialog = IniGuideDialog(parent=self)
        self._guide_dialog.show()
        self._guide_dialog.raise_()
        self._guide_dialog.activateWindow()

    def reject(self) -> None:
        """닫기 / Esc / 창 X (QDialog.closeEvent → reject) 모두 저장 여부를 먼저 묻습니다."""
        if self._confirm_discard():
            super().reject()
