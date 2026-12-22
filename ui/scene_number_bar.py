# ddl_scene_finder/ui/scene_number_bar.py
"""
상단 씬넘버 입력 바.

  SOURCE [ 씬 파일 / 폴더 경로 ]      ← source_widget: MainWindow 가 배너 등에 배치
  ┌────────────────────────────────────────────────────────────────────┐
  │ (header: PROJECT [▼])  ┌ SCENE ─────────────────────┐ [SET ] [RESET] │
  │                        │ SEASON  [  1]  FRAME       │ [COPY] [PASTE] │
  │                        │ EPISODE [  5]  [ 101]      │                │
  │                        │ ...            - [ 120]    │                │
  │                        └────────────────────────────┘                │
  └────────────────────────────────────────────────────────────────────┘
  SCENE 박스 = SET 으로 확정되는 범위 (씬넘버 ~ frame)

필드
  - 일반 필드는 왼쪽 폼, *_range_start / *_range_end 쌍은 가운데에 범위로 쌓입니다.
  - ini 에서 "값" 으로 지정된 필드는 고정값: 표시만 되고 수정 / 복사되지 않습니다.

확정 (SET)
  - 필드 값은 입력 즉시 반영되지 않습니다.
  - 필드에서 Enter      → 필드 값 확정 (values_applied). 그 필드 글자를 전체 선택해 바로 다시 입력 가능
  - SOURCE 에서 Enter   → SOURCE 경로 파싱 요청 (source_submitted)
  - SET                 → SOURCE 가 마지막으로 사용한 경로와 다르면 SOURCE 파싱, 아니면 필드 값 확정
  - PASTE               → COPY 한 값을 채우고 바로 확정
                          (클립보드에 붙여넣을 수 있는 값이 있을 때만 활성화.
                           클립보드 변경 / 창 활성화 / 버튼에 마우스를 올릴 때 다시 확인)
  - RESET               → 필드를 마지막으로 확정한 값으로 되돌림 (바뀐 필드가 있을 때만 활성화)

표시 상태
  - 필드 배경 붉은색   : 마지막으로 확정한 값과 다름
  - 필드 회색          : 초기값 (또는 고정값)
  - SOURCE 녹색 (잠시) : 방금 씬넘버 추출에 성공한 경로
  - SOURCE 회색        : 이미 사용된(씬넘버를 추출한) 경로
  - SOURCE 붉은 테두리 : 일치하는 rule 이 없던 경로
  - SET 강조           : 확정되지 않은 변경이 있음

경로 파싱은 프로젝트 설정이 필요하므로 이 위젯은 시그널만 내보내고,
MainWindow 가 파싱 후 mark_source_used() / mark_source_invalid() 와 set_values(..., apply=True) 를 호출합니다.
"""

from __future__ import annotations

import json
from typing import Dict, Optional, Union

from third_party.fxgui_bridge import QtCore, QtWidgets, repolish
from core.ini_parser import FieldSpec, group_fields

FieldWidget = Union[QtWidgets.QSpinBox, QtWidgets.QLineEdit]

_ENTER_KEYS = (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter)

_FIELD_FIXED = "fixed"
_FIELD_MODIFIED = "modified"
_FIELD_DEFAULT = "default"

_SOURCE_USED = "used"
_SOURCE_SUCCESS = "success"
_SOURCE_INVALID = "invalid"
_SOURCE_SUCCESS_MS = 1200  # 추출 성공 표시(녹색) 시간

_MAX_CLIPBOARD_LENGTH = 10000  # 이보다 긴 클립보드 텍스트는 씬넘버로 보지 않음


class _PathLineEdit(QtWidgets.QLineEdit):
    """탐색기에서 파일/폴더를 끌어다 놓으면 로컬 경로를 입력하는 QLineEdit."""

    dropped = QtCore.Signal(str)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event):
        urls = [u for u in event.mimeData().urls() if u.isLocalFile()]
        if not urls:
            super().dropEvent(event)
            return
        path = QtCore.QDir.toNativeSeparators(urls[0].toLocalFile())
        self.setText(path)
        event.acceptProposedAction()
        self.dropped.emit(path)


def _set_property(widget: QtWidgets.QWidget, name: str, value) -> None:
    """값이 바뀔 때만 property 를 갱신하고 스타일을 다시 적용합니다."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        repolish(widget)


class SceneNumberBar(QtWidgets.QWidget):
    """
    Signals:
        values_applied(dict):  필드 값이 확정되었을 때 (고정값 포함 전체 필드)
        source_submitted(str): SOURCE 경로 파싱이 요청되었을 때
    """
    values_applied = QtCore.Signal(dict)
    source_submitted = QtCore.Signal(str)

    def __init__(self, parent=None, embed_source: bool = True):
        """
        Args:
            embed_source: True 면 SOURCE 입력란을 이 위젯 맨 위에 둡니다.
                          False 면 배치하지 않으므로 호출 측이 source_widget 을 직접 배치합니다.
        """
        super().__init__(parent)
        self._specs: Dict[str, FieldSpec] = {}
        self._fields: Dict[str, FieldWidget] = {}
        self._applied_values: dict = {}
        self._used_source = ""
        self._source_invalid = False
        self._source_user_edited = False  # 사용자가 SOURCE 를 직접 고쳤고 아직 적용하지 않음
        self._source_flash_timer = QtCore.QTimer(self)
        self._source_flash_timer.setSingleShot(True)
        self._source_flash_timer.setInterval(_SOURCE_SUCCESS_MS)
        self._source_flash_timer.timeout.connect(self._refresh_states)
        self._fields_container: Optional[QtWidgets.QWidget] = None
        self._build_ui(embed_source)

        QtWidgets.QApplication.clipboard().dataChanged.connect(self._refresh_paste_enabled)
        self._refresh_paste_enabled()

    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self, embed_source: bool):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(6)

        self.source_widget = self._build_source_widget()
        if embed_source:
            root.addWidget(self.source_widget)

        # 버튼 2x2 를 기준으로: 0행 = header(프로젝트 선택 등) + COPY/SET, 1행~ = 필드 + PASTE/RESET
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(3)
        grid.setVerticalSpacing(4)
        headers_slot = QtWidgets.QVBoxLayout()
        self._header_slot = QtWidgets.QHBoxLayout()
        self._header_slot.setContentsMargins(0, 0, 0, 0)
        # SET 으로 확정되는 필드(씬넘버 ~ frame)는 SCENE 박스로 묶어 구역을 표시합니다.
        self._scene_box = QtWidgets.QGroupBox("SCENE")
        self._scene_box.setObjectName("sceneBox")
        self._fields_slot = QtWidgets.QHBoxLayout(self._scene_box)
        self._fields_slot.setContentsMargins(8, 6, 8, 6)
        headers_slot.addLayout(self._header_slot)
        grid.addLayout(headers_slot, 0, 0)
        grid.addWidget(self._scene_box, 0, 1)
        btn_grid = QtWidgets.QGridLayout()
        btn_grid.setHorizontalSpacing(2)
        btn_grid.setVerticalSpacing(2)
        self._add_buttons(btn_grid)
        grid.addLayout(btn_grid, 0, 2)
        grid.setColumnStretch(0, 2)
        # grid.setRowStretch(2, 1)
        root.addLayout(grid)

    def _build_source_widget(self) -> QtWidgets.QWidget:
        widget = QtWidgets.QWidget()
        row = self._source_row = QtWidgets.QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QtWidgets.QLabel("SOURCE"))
        self._source_edit = _PathLineEdit()
        self._source_edit.setProperty("role", "source")
        self._source_edit.setClearButtonEnabled(True)
        self._source_edit.setPlaceholderText(
            "씬 파일 또는 폴더 경로 — Enter / SET 으로 씬넘버 추출 (끌어다 놓기 가능)"
        )
        self._source_edit.textEdited.connect(self._on_source_edited)
        self._source_edit.returnPressed.connect(self._submit_source)
        self._source_edit.dropped.connect(self._on_source_edited)
        row.addWidget(self._source_edit, stretch=1)
        return widget

    def _add_buttons(self, grid: QtWidgets.QGridLayout) -> None:
        self._btn_copy = QtWidgets.QPushButton("COPY")
        self._btn_set = QtWidgets.QPushButton("SET")
        self._btn_paste = QtWidgets.QPushButton("PASTE")
        self._btn_reset = QtWidgets.QPushButton("RESET")
        buttons = (self._btn_set, self._btn_reset, self._btn_copy, self._btn_paste)
        for index, button in enumerate(buttons):
            button.setFixedWidth(64)
            button.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
            grid.addWidget(button, index // 2, index % 2, QtCore.Qt.AlignJustify)

        self._btn_copy.setToolTip("현재 씬넘버를 클립보드에 복사합니다 (JSON, 고정값 제외).")
        self._btn_paste.setToolTip("COPY 로 복사한 씬넘버를 붙여넣고 바로 적용합니다.")
        self._btn_reset.setToolTip("필드를 마지막으로 SET 한 값으로 되돌립니다.")
        self._btn_copy.clicked.connect(self._on_copy)
        self._btn_set.clicked.connect(self._on_set)
        self._btn_paste.clicked.connect(self._on_paste)
        self._btn_reset.clicked.connect(self._on_reset)
        self._btn_reset.setEnabled(False)
        # 비활성 버튼도 Enter(마우스 올림) 이벤트는 받으므로 그때 클립보드를 다시 확인합니다.
        self._btn_paste.installEventFilter(self)

    def _build_fields(self) -> QtWidgets.QWidget:
        """일반 필드 폼 + 범위 목록. 프로젝트가 바뀔 때마다 새로 만듭니다."""
        plain_names, ranges = group_fields(self._specs)

        container = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)

        form = QtWidgets.QFormLayout()
        form.setSpacing(4)
        form.setLabelAlignment(QtCore.Qt.AlignRight)
        for name in plain_names:
            form.addRow(self._make_label(name.upper()), self._make_field(self._specs[name]))
        layout.addLayout(form)

        if ranges:
            range_column = QtWidgets.QVBoxLayout()
            range_column.setSpacing(4)
            for range_spec in ranges:
                row = QtWidgets.QVBoxLayout()
                row.setSpacing(2)
                row.addWidget(self._make_label(range_spec.label.upper()))
                row.addWidget(self._make_field(self._specs[range_spec.start]))
                row.addWidget(QtWidgets.QLabel("-"))
                row.addWidget(self._make_field(self._specs[range_spec.end]))
                row.addStretch()
                range_column.addLayout(row)
            range_column.addStretch()
            layout.addLayout(range_column)

        return container

    @staticmethod
    def _make_label(text: str) -> QtWidgets.QLabel:
        return QtWidgets.QLabel(text + "  ")

    def _make_field(self, spec: FieldSpec) -> FieldWidget:
        if spec.is_number:
            widget = QtWidgets.QSpinBox()
            widget.setRange(0, 99999)
            widget.setFixedWidth(60)
            widget.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
            widget.setValue(int(spec.default))
            widget.valueChanged.connect(self._refresh_states)
        else:
            widget = QtWidgets.QLineEdit(str(spec.default))
            widget.setFixedWidth(80)
            widget.setPlaceholderText(spec.name)
            widget.textChanged.connect(self._refresh_states)

        if spec.fixed:
            # 고정값: 표시만 하고 포커스 / 선택 / 컨텍스트 메뉴(복사)를 모두 막습니다.
            widget.setReadOnly(True)
            widget.setFocusPolicy(QtCore.Qt.NoFocus)
            widget.setContextMenuPolicy(QtCore.Qt.NoContextMenu)
            widget.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        else:
            widget.installEventFilter(self)

        self._fields[spec.name] = widget
        return widget

    # ──────────────────────────────────────────
    # 퍼블릭 API: 필드
    # ──────────────────────────────────────────

    def set_fields(self, specs: Dict[str, FieldSpec]) -> None:
        """프로젝트의 RULE 정의로 필드를 다시 만듭니다. 값은 기본값이 되며 확정되지 않습니다."""
        if self._fields_container is not None:
            self._fields_slot.removeWidget(self._fields_container)
            self._fields_container.deleteLater()
        self._specs = dict(specs)
        self._fields = {}
        self._applied_values = {}
        self._fields_container = self._build_fields()
        self._fields_slot.addWidget(self._fields_container)
        self._refresh_states()
        self._refresh_paste_enabled()  # 붙여넣기 가능 여부는 필드 구성에 따라 달라짐

    def set_header_widget(self, widget: QtWidgets.QWidget) -> None:
        """COPY / SET 버튼 왼쪽 (필드 위) 자리에 위젯을 둡니다. (예: 프로젝트 선택)"""
        self._header_slot.addWidget(widget)
        self._header_slot.setAlignment(QtCore.Qt.AlignTop)
        self._header_slot.addStretch()

    def values(self) -> dict:
        """필드에 입력된 현재 값 (확정 여부와 무관, 고정값 포함)."""
        return {
            name: widget.value() if isinstance(widget, QtWidgets.QSpinBox) else widget.text()
            for name, widget in self._fields.items()
        }

    @property
    def applied_values(self) -> dict:
        """마지막으로 확정된 값."""
        return dict(self._applied_values)

    def set_values(self, values: dict, apply: bool = False) -> None:
        """values 에 있는 필드만 채웁니다 (고정값 필드는 무시). apply=True 면 바로 확정합니다."""
        for name, widget in self._fields.items():
            if name not in values or self._specs[name].fixed:
                continue
            value = values[name]
            with QtCore.QSignalBlocker(widget):
                if isinstance(widget, QtWidgets.QSpinBox):
                    try:
                        widget.setValue(int(value))
                    except (TypeError, ValueError):
                        pass
                else:
                    widget.setText("" if value is None else str(value))
        if apply:
            self.apply_fields()
        else:
            self._refresh_states()

    def apply_fields(self) -> None:
        """현재 필드 값을 확정하고 values_applied 를 내보냅니다."""
        self._applied_values = self.values()
        self._refresh_states()
        self.values_applied.emit(self.applied_values)

    # ──────────────────────────────────────────
    # 퍼블릭 API: SOURCE
    # ──────────────────────────────────────────

    def source_text(self) -> str:
        return self._source_edit.text()

    @property
    def used_source(self) -> str:
        """마지막으로 씬넘버 추출에 사용된 SOURCE 경로."""
        return self._used_source

    @property
    def source_has_user_edits(self) -> bool:
        """사용자가 SOURCE 를 직접 고쳤고 아직 적용(SET)하지 않았는지. 자동으로 덮어쓰기 전에 확인합니다."""
        return self._source_user_edited and self._is_source_pending()

    def add_source_widget(self, widget: QtWidgets.QWidget) -> None:
        """SOURCE 입력란 오른쪽에 위젯을 둡니다. (예: DCC 추적 락 버튼)"""
        self._source_row.addWidget(widget)

    def set_source_path(self, path: str, submit: bool = False) -> None:
        """SOURCE 칸을 코드에서 채웁니다 (DCC 연동, 이력 이동 등). submit=True 면 바로 파싱을 요청합니다."""
        self._source_edit.setText(path)
        self._source_edit.setCursorPosition(0)
        self._source_invalid = False
        self._source_user_edited = False
        self._refresh_states()
        if submit:
            self._submit_source()

    def mark_source_used(self, path: str, flash: bool = False) -> None:
        """path 로 씬넘버 추출에 성공했음을 표시합니다. flash=True 면 SOURCE 를 잠시 녹색으로 표시합니다."""
        self._used_source = path.strip()
        self._source_invalid = False
        self._source_user_edited = False
        if flash:
            self._source_flash_timer.start()
        else:
            self._source_flash_timer.stop()
        self._refresh_states()

    def mark_source_invalid(self) -> None:
        """현재 SOURCE 와 일치하는 rule 이 없음을 표시합니다."""
        self._source_invalid = True
        self._refresh_states()

    # ──────────────────────────────────────────
    # 이벤트 / 슬롯
    # ──────────────────────────────────────────

    def eventFilter(self, watched, event):
        if watched is self._btn_paste and event.type() == QtCore.QEvent.Enter:
            self._refresh_paste_enabled()
            return False
        if (event.type() == QtCore.QEvent.KeyPress
                and event.key() in _ENTER_KEYS
                and watched in self._fields.values()):
            if isinstance(watched, QtWidgets.QSpinBox):
                watched.interpretText()  # 입력 중인 텍스트를 값으로 반영
            self.apply_fields()
            watched.selectAll()  # 바로 다음 값을 덮어 입력할 수 있도록 확정한 필드 글자를 전체 선택
            return True
        return super().eventFilter(watched, event)

    def changeEvent(self, event):
        if event.type() == QtCore.QEvent.ActivationChange and self.isActiveWindow():
            self._refresh_paste_enabled()  # 다른 프로그램에서 복사하고 돌아왔을 때
        super().changeEvent(event)

    def _on_source_edited(self, *_):
        self._source_invalid = False
        self._source_user_edited = True
        self._refresh_states()

    def _submit_source(self):
        path = self._source_edit.text().strip()
        if path:
            self.source_submitted.emit(path)

    def _on_set(self):
        if self._is_source_pending():
            self._submit_source()
        else:
            self.apply_fields()

    def _on_copy(self):
        copyable = {k: v for k, v in self.values().items() if not self._specs[k].fixed}
        QtWidgets.QApplication.clipboard().setText(json.dumps(copyable, ensure_ascii=False))

    def _on_paste(self):
        values = self._clipboard_values()
        if values:
            self.set_values(values, apply=True)
        self._refresh_paste_enabled()

    def _on_reset(self):
        self.set_values(self._applied_values)

    # ──────────────────────────────────────────
    # 클립보드
    # ──────────────────────────────────────────

    def _clipboard_values(self) -> dict:
        """
        클립보드의 JSON 에서 현재 필드에 붙여넣을 수 있는 값만 골라냅니다.
        고정값 필드, 없는 필드, 타입이 맞지 않는 값은 제외합니다. 없으면 빈 dict.
        """
        text = QtWidgets.QApplication.clipboard().text()
        if not text or len(text) > _MAX_CLIPBOARD_LENGTH or not text.lstrip().startswith("{"):
            return {}
        try:
            data = json.loads(text)
        except ValueError:
            return {}
        if not isinstance(data, dict):
            return {}

        values = {}
        for name, value in data.items():
            spec = self._specs.get(name)
            if spec is None or spec.fixed or isinstance(value, (bool, dict, list)) or value is None:
                continue
            if spec.is_number:
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    continue
            values[name] = value
        return values

    def _refresh_paste_enabled(self, *_):
        can_paste = bool(self._clipboard_values())
        self._btn_paste.setEnabled(can_paste)
        self._btn_paste.setToolTip(
            "COPY 로 복사한 씬넘버를 붙여넣고 바로 적용합니다." if can_paste
            else "클립보드에 붙여넣을 수 있는 씬넘버가 없습니다."
        )

    # ──────────────────────────────────────────
    # 표시 상태
    # ──────────────────────────────────────────

    def _is_source_pending(self) -> bool:
        text = self._source_edit.text().strip()
        return bool(text) and text != self._used_source

    def _field_state(self, name: str, value) -> str:
        spec = self._specs[name]
        if spec.fixed:
            return _FIELD_FIXED
        if name in self._applied_values and value != self._applied_values[name]:
            return _FIELD_MODIFIED
        if value == spec.default:
            return _FIELD_DEFAULT
        return ""

    def _refresh_states(self, *_):
        any_modified = False
        for name, value in self.values().items():
            state = self._field_state(name, value)
            any_modified |= state == _FIELD_MODIFIED
            _set_property(self._fields[name], "fieldState", state)

        source_pending = self._is_source_pending()
        if self._source_invalid:
            source_state = _SOURCE_INVALID
        elif self._source_edit.text().strip() and not source_pending:
            source_state = _SOURCE_SUCCESS if self._source_flash_timer.isActive() else _SOURCE_USED
        else:
            source_state = ""
        _set_property(self._source_edit, "state", source_state)

        _set_property(self._btn_set, "pending", any_modified or source_pending)
        self._btn_reset.setEnabled(any_modified)
        if source_pending:
            tip = "SOURCE 경로에서 씬넘버를 추출합니다."
        elif any_modified:
            tip = "변경된 씬넘버를 적용합니다."
        else:
            tip = "적용된 상태입니다."
        self._btn_set.setToolTip(tip)
