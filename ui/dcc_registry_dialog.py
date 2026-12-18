# ddl_scene_finder/ui/dcc_registry_dialog.py
"""
DCC 프로그램 목록 편집 창 (config/dcc.ini). Settings 와 별개의 창입니다.

  ┌ 프로그램 목록 ──────────────────────────────────────────────┐
  │ 사용 | 이름 | 실행 파일 패턴 | 확장자 | 제목 정규식(선택)   │ [추가] [복제] [삭제] [▲] [▼]
  └─────────────────────────────────────────────────────────────┘
  ┌ 인식 테스트 ────────────────────────────────────────────────┐
  │ 실행 파일 [houdinifx.exe ]  [맨 앞 창 가져오기 (3초 후)]    │
  │ 창 제목   [*Y:/proj/a.hip - Houdini FX 21.0              ]  │
  │ → Houdini : Y:/proj/a.hip                [이 프로그램 추가] │
  └─────────────────────────────────────────────────────────────┘
  [dcc.ini 직접 열기]                               [저장] [취소]

목록 위쪽 프로그램이 우선합니다 (실행 파일 패턴이 겹칠 때).
저장하면 DCC 추적이 다음 DCC 선택 때 새 목록을 사용합니다.
"""

from __future__ import annotations

import os
import re
from typing import List, Optional, Tuple

from third_party.fxgui_bridge import QtCore, QtGui, QtWidgets
from core import window_probe
from core.app_settings import DEFAULT_DCC_REGISTRY_PATH
from core.dcc_registry import DccProgram, load_dcc_registry, save_dcc_registry, split_list

_COL_ENABLED, _COL_NAME, _COL_PROCESS, _COL_EXTENSIONS, _COL_TITLE = range(5)
_HEADERS = ("사용", "이름", "실행 파일 패턴", "확장자", "제목 정규식 (선택)")
_HEADER_TIPS = (
    "끄면 이 프로그램은 인식하지 않습니다.",
    "툴에 표시될 이름 (중복 불가)",
    "실행 파일 이름 패턴. 쉼표 구분, * ? 사용 가능 (예: houdini*.exe, happrentice.exe)\n"
    "버전마다 설치 경로가 달라도 exe 이름은 같으므로 한 번만 적으면 됩니다.",
    "씬 파일 확장자. 쉼표 구분 (예: hip, hipnc)\n"
    "제목에서 이 확장자로 끝나는 절대 경로를 찾고, 없으면 파일 이름을 찾습니다.",
    "제목 형식이 특이할 때만. (?P<path>...) 그룹이 경로입니다.",
)
_GRAB_DELAY_SECONDS = 3
_INVALID_BRUSH = QtGui.QBrush(QtGui.QColor(210, 60, 60, 90))


class DccRegistryDialog(QtWidgets.QDialog):
    """저장 → dcc.ini 갱신 후 accept. 취소 → 변경 없음."""

    def __init__(self, registry_path: str = DEFAULT_DCC_REGISTRY_PATH, parent=None):
        super().__init__(parent)
        self._registry_path = registry_path
        self._grab_remaining = 0
        self._grab_timer = QtCore.QTimer(self)
        self._grab_timer.setInterval(1000)
        self._grab_timer.timeout.connect(self._on_grab_tick)

        self.setWindowTitle("DCC 프로그램 목록")
        self.setMinimumSize(760, 480)
        self._build_ui()
        self._load_rows()

    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 10)
        layout.setSpacing(10)

        layout.addWidget(self._build_list_group(), stretch=1)
        layout.addWidget(self._build_test_group())

        bottom = QtWidgets.QHBoxLayout()
        open_file_btn = QtWidgets.QPushButton("dcc.ini 직접 열기")
        open_file_btn.setToolTip(self._registry_path)
        open_file_btn.clicked.connect(self._open_registry_file)
        bottom.addWidget(open_file_btn)
        bottom.addStretch()
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        bottom.addWidget(buttons)
        layout.addLayout(bottom)

    def _build_list_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("인식할 프로그램 (위쪽이 우선)")
        row = QtWidgets.QHBoxLayout(group)

        self._table = QtWidgets.QTableWidget(0, len(_HEADERS))
        for column, (text, tip) in enumerate(zip(_HEADERS, _HEADER_TIPS)):
            item = QtWidgets.QTableWidgetItem(text)
            item.setToolTip(tip)
            self._table.setHorizontalHeaderItem(column, item)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(_COL_ENABLED, QtWidgets.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(_COL_NAME, QtWidgets.QHeaderView.Interactive)
        header.setSectionResizeMode(_COL_PROCESS, QtWidgets.QHeaderView.Stretch)
        header.setSectionResizeMode(_COL_EXTENSIONS, QtWidgets.QHeaderView.Interactive)
        header.setSectionResizeMode(_COL_TITLE, QtWidgets.QHeaderView.Stretch)
        self._table.setColumnWidth(_COL_NAME, 120)
        self._table.setColumnWidth(_COL_EXTENSIONS, 110)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self._table.itemChanged.connect(self._on_table_changed)
        row.addWidget(self._table, stretch=1)

        side = QtWidgets.QVBoxLayout()
        for text, slot in (
            ("추가", self._add_row),
            ("복제", self._duplicate_row),
            ("삭제", self._remove_row),
            ("▲ 위로", lambda: self._move_row(-1)),
            ("▼ 아래로", lambda: self._move_row(1)),
        ):
            button = QtWidgets.QPushButton(text)
            button.clicked.connect(slot)
            side.addWidget(button)
        side.addStretch()
        row.addLayout(side)
        return group

    def _build_test_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("인식 테스트")
        form = QtWidgets.QFormLayout(group)

        exe_row = QtWidgets.QHBoxLayout()
        self._test_exe_edit = QtWidgets.QLineEdit()
        self._test_exe_edit.setPlaceholderText("예: houdinifx.exe")
        self._grab_button = QtWidgets.QPushButton()
        self._grab_button.setToolTip(
            "누른 뒤 3초 안에 확인할 프로그램 창을 클릭하면\n그 창의 실행 파일 이름과 제목을 가져옵니다."
        )
        self._grab_button.clicked.connect(self._start_grab)
        self._grab_button.setEnabled(window_probe.AVAILABLE)
        exe_row.addWidget(self._test_exe_edit, stretch=1)
        exe_row.addWidget(self._grab_button)
        form.addRow("실행 파일:", exe_row)

        self._test_title_edit = QtWidgets.QLineEdit()
        self._test_title_edit.setPlaceholderText("예: *Y:/proj/scene.hip - Houdini FX 21.0")
        form.addRow("창 제목:", self._test_title_edit)

        result_row = QtWidgets.QHBoxLayout()
        self._test_result_label = QtWidgets.QLabel()
        self._test_result_label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self._add_from_test_button = QtWidgets.QPushButton("이 프로그램 추가")
        self._add_from_test_button.setToolTip("실행 파일 이름과 제목의 확장자로 새 항목을 만듭니다.")
        self._add_from_test_button.clicked.connect(self._add_row_from_test)
        result_row.addWidget(self._test_result_label, stretch=1)
        result_row.addWidget(self._add_from_test_button)
        form.addRow("결과:", result_row)

        self._test_exe_edit.textChanged.connect(self._update_test_result)
        self._test_title_edit.textChanged.connect(self._update_test_result)
        self._reset_grab_button()
        return group

    # ──────────────────────────────────────────
    # 표 ↔ DccProgram
    # ──────────────────────────────────────────

    def _load_rows(self) -> None:
        for program in load_dcc_registry(self._registry_path).programs:
            self._insert_row(self._table.rowCount(), _program_to_cells(program))
        self._validate_rows()

    def _insert_row(self, row: int, cells: Tuple[bool, str, str, str, str]) -> None:
        enabled, *texts = cells
        with QtCore.QSignalBlocker(self._table):
            self._table.insertRow(row)
            check_item = QtWidgets.QTableWidgetItem()
            check_item.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
            check_item.setCheckState(QtCore.Qt.Checked if enabled else QtCore.Qt.Unchecked)
            self._table.setItem(row, _COL_ENABLED, check_item)
            for column, text in enumerate(texts, start=_COL_NAME):
                self._table.setItem(row, column, QtWidgets.QTableWidgetItem(text))
        self._validate_rows()

    def _row_cells(self, row: int) -> Tuple[bool, str, str, str, str]:
        def text(column: int) -> str:
            item = self._table.item(row, column)
            return item.text() if item else ""
        enabled_item = self._table.item(row, _COL_ENABLED)
        enabled = enabled_item is not None and enabled_item.checkState() == QtCore.Qt.Checked
        return enabled, text(_COL_NAME), text(_COL_PROCESS), text(_COL_EXTENSIONS), text(_COL_TITLE)

    def _row_program(self, row: int) -> DccProgram:
        """행을 DccProgram 으로. 값이 잘못되었으면 ValueError."""
        enabled, name, processes, extensions, title_regex = self._row_cells(row)
        return DccProgram(
            name=name,
            processes=split_list(processes),
            extensions=split_list(extensions),
            title_regex=title_regex,
            enabled=enabled,
        )

    def _collect_programs(self) -> Tuple[List[DccProgram], List[str]]:
        """(올바른 프로그램 목록, 오류 메시지 목록)"""
        programs, errors, seen_names = [], [], set()
        for row in range(self._table.rowCount()):
            try:
                program = self._row_program(row)
            except ValueError as e:
                errors.append(f"{row + 1}행: {e}")
                continue
            if program.name.lower() in seen_names:
                errors.append(f"{row + 1}행: 이름 '{program.name}' 이(가) 중복됩니다.")
                continue
            seen_names.add(program.name.lower())
            programs.append(program)
        return programs, errors

    def _validate_rows(self) -> None:
        """잘못된 행은 붉게 표시하고 툴팁에 이유를 보여줍니다."""
        seen_names = set()
        with QtCore.QSignalBlocker(self._table):
            for row in range(self._table.rowCount()):
                try:
                    program = self._row_program(row)
                    if program.name.lower() in seen_names:
                        raise ValueError(f"이름 '{program.name}' 이(가) 중복됩니다.")
                    seen_names.add(program.name.lower())
                    error = ""
                except ValueError as e:
                    error = str(e)
                for column in range(self._table.columnCount()):
                    item = self._table.item(row, column)
                    if item is None:
                        continue
                    item.setBackground(_INVALID_BRUSH if error else QtGui.QBrush())
                    item.setToolTip(error or _HEADER_TIPS[column])
        self._update_test_result()

    # ──────────────────────────────────────────
    # 목록 편집 슬롯
    # ──────────────────────────────────────────

    def _current_row(self) -> int:
        return self._table.currentRow()

    def _select_row(self, row: int) -> None:
        self._table.setCurrentCell(row, _COL_NAME)

    def _add_row(self, cells: Optional[Tuple[bool, str, str, str, str]] = None) -> None:
        row = self._table.rowCount()
        self._insert_row(row, cells or (True, self._unique_name("New DCC"), "", "", ""))
        self._select_row(row)
        self._table.editItem(self._table.item(row, _COL_NAME))

    def _duplicate_row(self) -> None:
        row = self._current_row()
        if row < 0:
            return
        enabled, name, *rest = self._row_cells(row)
        self._insert_row(row + 1, (enabled, self._unique_name(f"{name} copy"), *rest))
        self._select_row(row + 1)

    def _remove_row(self) -> None:
        row = self._current_row()
        if row < 0:
            return
        self._table.removeRow(row)
        self._validate_rows()
        if self._table.rowCount():
            self._select_row(min(row, self._table.rowCount() - 1))

    def _move_row(self, offset: int) -> None:
        row = self._current_row()
        target = row + offset
        if row < 0 or not 0 <= target < self._table.rowCount():
            return
        cells = self._row_cells(row)
        with QtCore.QSignalBlocker(self._table):
            self._table.removeRow(row)
        self._insert_row(target, cells)
        self._select_row(target)

    def _unique_name(self, base: str) -> str:
        names = {self._row_cells(r)[1].lower() for r in range(self._table.rowCount())}
        name, index = base, 2
        while name.lower() in names:
            name, index = f"{base} {index}", index + 1
        return name

    def _on_table_changed(self, _item) -> None:
        self._validate_rows()

    # ──────────────────────────────────────────
    # 인식 테스트
    # ──────────────────────────────────────────

    def _update_test_result(self, *_):
        exe, title = self._test_exe_edit.text().strip(), self._test_title_edit.text()
        self._add_from_test_button.setEnabled(bool(exe))
        if not exe and not title:
            self._test_result_label.setText("실행 파일과 창 제목을 입력하거나 창을 가져오세요.")
            return

        programs, _errors = self._collect_programs()
        program = next((p for p in programs if p.enabled and p.matches_process(exe)), None)
        if program is None:
            self._test_result_label.setText("인식 안 됨: 실행 파일 패턴이 맞는 (사용 중인) 프로그램이 없습니다.")
            return
        self._add_from_test_button.setEnabled(False)
        path = program.scene_path_from_title(title)
        if not path:
            self._test_result_label.setText(f"{program.name} : 제목에서 씬 파일을 찾지 못했습니다 (무시됨).")
        elif re.search(r"[\\/]", path):
            self._test_result_label.setText(f"{program.name} : {path}")
        else:
            self._test_result_label.setText(f"{program.name} : {path}  (파일 이름만 — 파일명 rule 로만 추측)")

    def _start_grab(self) -> None:
        self._grab_remaining = _GRAB_DELAY_SECONDS
        self._grab_button.setEnabled(False)
        self._grab_button.setText(f"{self._grab_remaining}초 안에 창을 클릭하세요…")
        self._grab_timer.start()

    def _on_grab_tick(self) -> None:
        self._grab_remaining -= 1
        if self._grab_remaining > 0:
            self._grab_button.setText(f"{self._grab_remaining}초 안에 창을 클릭하세요…")
            return
        self._grab_timer.stop()
        self._reset_grab_button()

        hwnd = window_probe.foreground_window()
        if window_probe.window_pid(hwnd) == os.getpid():
            self._test_result_label.setText("이 툴의 창이 선택되어 있었습니다. 다시 시도하세요.")
            return
        self._test_exe_edit.setText(window_probe.window_process_name(hwnd))
        self._test_title_edit.setText(window_probe.window_title(window_probe.root_window(hwnd)))
        self._test_title_edit.setCursorPosition(0)
        self.raise_()
        self.activateWindow()

    def _reset_grab_button(self) -> None:
        self._grab_button.setText(f"맨 앞 창 가져오기 ({_GRAB_DELAY_SECONDS}초 후)")
        self._grab_button.setEnabled(window_probe.AVAILABLE)

    def _add_row_from_test(self) -> None:
        exe = self._test_exe_edit.text().strip().lower()
        if not exe:
            return
        stem = os.path.splitext(exe)[0]
        extension = _guess_extension(self._test_title_edit.text())
        self._add_row((True, self._unique_name(stem.title()), exe, extension, ""))

    # ──────────────────────────────────────────
    # 저장
    # ──────────────────────────────────────────

    def _on_save(self) -> None:
        programs, errors = self._collect_programs()
        if errors:
            QtWidgets.QMessageBox.warning(
                self, "저장할 수 없음", "잘못된 항목을 고쳐 주세요.\n\n" + "\n".join(errors)
            )
            return
        try:
            save_dcc_registry(programs, self._registry_path)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "저장 실패", f"{self._registry_path}\n{e}")
            return
        self.accept()

    def _open_registry_file(self) -> None:
        try:
            os.startfile(self._registry_path)
        except (OSError, AttributeError) as e:
            QtWidgets.QMessageBox.warning(self, "열기 실패", f"{self._registry_path}\n{e}")


def _program_to_cells(program: DccProgram) -> Tuple[bool, str, str, str, str]:
    return (
        program.enabled,
        program.name,
        ", ".join(program.processes),
        ", ".join(program.extensions),
        program.title_regex,
    )


def _guess_extension(title: str) -> str:
    """제목에서 파일 확장자처럼 보이는 것 (예: 'a.hip - Houdini' → 'hip'). 없으면 빈 문자열."""
    matches = re.findall(r"\.([A-Za-z][A-Za-z0-9]{0,5})(?![\w.])", title)
    return matches[0].lower() if matches else ""
