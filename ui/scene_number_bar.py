# ddl_scene_finder/ui/scene_number_bar.py
"""
상단 씬넘버 입력 바.

  ┌ SOURCE [ 씬 파일 / 폴더 경로 (탐색기 주소창처럼 언제든 수정 가능) ] ┐
  │ SEASON  [  1]   FRAME [ 101] - [ 120]            [COPY ] [SET  ]   │
  │ EPISODE [  5]   ...                              [PASTE] [RESET]   │
  │ ...                                                                │
  └────────────────────────────────────────────────────────────────────┘

필드
  - 일반 필드는 왼쪽 폼, *_range_start / *_range_end 쌍은 가운데에 범위로 쌓입니다.
  - ini 에서 "값" 으로 지정된 필드는 고정값: 표시만 되고 수정 / 복사되지 않습니다.

확정 (SET)
  - 필드 값은 입력 즉시 반영되지 않습니다.
  - 필드에서 Enter      → 필드 값 확정 (values_applied)
  - SOURCE 에서 Enter   → SOURCE 경로 파싱 요청 (source_submitted)
  - SET                 → SOURCE 가 마지막으로 사용한 경로와 다르면 SOURCE 파싱, 아니면 필드 값 확정
  - PASTE               → COPY 한 값을 채우고 바로 확정
  - RESET               → 필드를 마지막으로 확정한 값으로 되돌림 (확정 상태는 그대로)

표시 상태
  - 필드 배경 붉은색   : 마지막으로 확정한 값과 다름
  - 필드 회색          : 초기값 (또는 고정값)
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
_SOURCE_INVALID = "invalid"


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

    def __init__(self, parent=None):
        super().__init__(parent)
        self._specs: Dict[str, FieldSpec] = {}
        self._fields: Dict[str, FieldWidget] = {}
        self._applied_values: dict = {}
        self._used_source = ""
        self._source_invalid = False
        self._fields_container: Optional[QtWidgets.QWidget] = None
        self._build_ui()

    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(6)

        source_row = QtWidgets.QHBoxLayout()
        source_row.addWidget(QtWidgets.QLabel("SOURCE"))
        self._source_edit = _PathLineEdit()
        self._source_edit.setProperty("role", "source")
        self._source_edit.setClearButtonEnabled(True)
        self._source_edit.setPlaceholderText(
            "씬 파일 또는 폴더 경로 — Enter / SET 으로 씬넘버 추출 (끌어다 놓기 가능)"
        )
        self._source_edit.textEdited.connect(self._on_source_edited)
        self._source_edit.returnPressed.connect(self._submit_source)
        self._source_edit.dropped.connect(self._on_source_edited)
        source_row.addWidget(self._source_edit, stretch=1)
        root.addLayout(source_row)

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(6)
        self._fields_slot = QtWidgets.QHBoxLayout()
        self._fields_slot.setContentsMargins(0, 0, 0, 0)
        body.addLayout(self._fields_slot)
        body.addStretch()
        body.addLayout(self._build_buttons())
        root.addLayout(body)

    def _build_buttons(self) -> QtWidgets.QVBoxLayout:
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(3)
        self._btn_copy = QtWidgets.QPushButton("COPY")
        self._btn_set = QtWidgets.QPushButton("SET")
        self._btn_paste = QtWidgets.QPushButton("PASTE")
        self._btn_reset = QtWidgets.QPushButton("RESET")
        buttons = (self._btn_copy, self._btn_set, self._btn_paste, self._btn_reset)
        for index, button in enumerate(buttons):
            button.setFixedWidth(54)
            grid.addWidget(button, index // 2, index % 2)

        self._btn_copy.setToolTip("현재 씬넘버를 클립보드에 복사합니다 (JSON, 고정값 제외).")
        self._btn_paste.setToolTip("COPY 로 복사한 씬넘버를 붙여넣고 바로 적용합니다.")
        self._btn_reset.setToolTip("필드를 마지막으로 SET 한 값으로 되돌립니다.")
        self._btn_copy.clicked.connect(self._on_copy)
        self._btn_set.clicked.connect(self._on_set)
        self._btn_paste.clicked.connect(self._on_paste)
        self._btn_reset.clicked.connect(self._on_reset)

        layout = QtWidgets.QVBoxLayout()
        layout.addLayout(grid)
        layout.addStretch()
        return layout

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
                row = QtWidgets.QHBoxLayout()
                row.setSpacing(4)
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

    def set_source_path(self, path: str, submit: bool = False) -> None:
        """SOURCE 칸을 코드에서 채웁니다 (DCC 연동, 이력 이동 등). submit=True 면 바로 파싱을 요청합니다."""
        self._source_edit.setText(path)
        self._source_edit.setCursorPosition(0)
        self._source_invalid = False
        self._refresh_states()
        if submit:
            self._submit_source()

    def mark_source_used(self, path: str) -> None:
        """path 로 씬넘버 추출에 성공했음을 표시합니다."""
        self._used_source = path.strip()
        self._source_invalid = False
        self._refresh_states()

    def mark_source_invalid(self) -> None:
        """현재 SOURCE 와 일치하는 rule 이 없음을 표시합니다."""
        self._source_invalid = True
        self._refresh_states()

    # ──────────────────────────────────────────
    # 이벤트 / 슬롯
    # ──────────────────────────────────────────

    def eventFilter(self, watched, event):
        if (event.type() == QtCore.QEvent.KeyPress
                and event.key() in _ENTER_KEYS
                and watched in self._fields.values()):
            if isinstance(watched, QtWidgets.QSpinBox):
                watched.interpretText()  # 입력 중인 텍스트를 값으로 반영
            self.apply_fields()
            return True
        return super().eventFilter(watched, event)

    def _on_source_edited(self, *_):
        self._source_invalid = False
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
        try:
            data = json.loads(QtWidgets.QApplication.clipboard().text())
        except (TypeError, ValueError):
            return
        if isinstance(data, dict):
            self.set_values(data, apply=True)

    def _on_reset(self):
        self.set_values(self._applied_values)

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
            source_state = _SOURCE_USED
        else:
            source_state = ""
        _set_property(self._source_edit, "state", source_state)

        _set_property(self._btn_set, "pending", any_modified or source_pending)
        if source_pending:
            tip = "SOURCE 경로에서 씬넘버를 추출합니다."
        elif any_modified:
            tip = "변경된 씬넘버를 적용합니다."
        else:
            tip = "적용된 상태입니다."
        self._btn_set.setToolTip(tip)
