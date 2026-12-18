# ddl_scene_finder/ui/scene_number_bar.py
"""
상단 씬넘버 입력 바.

  ┌ SOURCE [ 씬 파일 / 폴더 경로 (탐색기 주소창처럼 언제든 수정 가능) ] ┐
  │ SEASON  [  1]                              FRAME [ 101]            │
  │ EPISODE [  5]                              [COPY ] [SET  ]          │
  │ ...                                        [PASTE] [RESET]          │
  └─────────────────────────────────────────────────────────────────────┘

필드 값은 입력 즉시 반영되지 않습니다 (SET / Enter 로 확정).
  - 필드에서 Enter            → 필드 값 확정 (values_applied)
  - SOURCE 에서 Enter         → SOURCE 경로를 파싱 요청 (source_submitted)
  - SET                       → SOURCE 를 수정했다면 SOURCE 파싱, 아니면 필드 값 확정
  - PASTE / RESET             → 값을 채우고 바로 확정
확정되지 않은 변경이 있으면 SET 버튼이 강조됩니다.

경로 파싱은 프로젝트 설정이 필요하므로 이 위젯은 시그널만 내보내고,
MainWindow 가 파싱 후 set_values(..., apply=True) 와 set_source_valid() 를 호출합니다.
"""

from __future__ import annotations

import json
from typing import Dict, Optional, Union

from third_party.fxgui_bridge import QtCore, QtWidgets, repolish
from core.ini_parser import FIELD_TYPE_NUMBER

FieldWidget = Union[QtWidgets.QSpinBox, QtWidgets.QLineEdit]

_ENTER_KEYS = (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter)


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


class SceneNumberBar(QtWidgets.QWidget):
    """
    Signals:
        values_applied(dict):  필드 값이 확정되었을 때
        source_submitted(str): SOURCE 경로 파싱이 요청되었을 때
        frame_changed(int):    FRAME 값 변경 시
    """
    values_applied = QtCore.Signal(dict)
    source_submitted = QtCore.Signal(str)
    frame_changed = QtCore.Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._field_types: Dict[str, str] = {}
        self._fields: Dict[str, FieldWidget] = {}
        self._applied_values: dict = {}
        self._source_dirty = False
        self._fields_container: Optional[QtWidgets.QWidget] = None
        self._build_ui()

    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(6)

        # ── SOURCE 경로 ─────────────────────────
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
        self._source_edit.dropped.connect(lambda _path: self._on_source_edited())
        source_row.addWidget(self._source_edit, stretch=1)
        root.addLayout(source_row)

        # ── 필드 + 버튼 ─────────────────────────
        body = QtWidgets.QHBoxLayout()
        body.setSpacing(6)
        self._fields_slot = QtWidgets.QVBoxLayout()
        self._fields_slot.setContentsMargins(0, 0, 0, 0)
        body.addLayout(self._fields_slot)
        body.addStretch()
        body.addLayout(self._build_controls())
        root.addLayout(body)

    def _build_controls(self) -> QtWidgets.QVBoxLayout:
        layout = QtWidgets.QVBoxLayout()
        layout.setSpacing(4)

        frame_row = QtWidgets.QHBoxLayout()
        frame_row.addWidget(QtWidgets.QLabel("FRAME"))
        self._frame_spinbox = QtWidgets.QSpinBox()
        self._frame_spinbox.setRange(0, 99999)
        self._frame_spinbox.setFixedWidth(70)
        self._frame_spinbox.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self._frame_spinbox.valueChanged.connect(self.frame_changed.emit)
        frame_row.addWidget(self._frame_spinbox)
        layout.addLayout(frame_row)

        grid = QtWidgets.QGridLayout()
        grid.setSpacing(3)
        self._btn_copy = QtWidgets.QPushButton("COPY")
        self._btn_set = QtWidgets.QPushButton("SET")
        self._btn_paste = QtWidgets.QPushButton("PASTE")
        self._btn_reset = QtWidgets.QPushButton("RESET")
        for index, button in enumerate((self._btn_copy, self._btn_set, self._btn_paste, self._btn_reset)):
            button.setFixedWidth(54)
            grid.addWidget(button, index // 2, index % 2)
        layout.addLayout(grid)

        self._btn_copy.setToolTip("현재 씬넘버를 클립보드에 복사합니다 (JSON).")
        self._btn_paste.setToolTip("COPY 로 복사한 씬넘버를 붙여넣고 바로 적용합니다.")
        self._btn_reset.setToolTip("모든 필드를 0 / 빈 값으로 초기화하고 적용합니다.")
        self._btn_copy.clicked.connect(self._on_copy)
        self._btn_set.clicked.connect(self._on_set)
        self._btn_paste.clicked.connect(self._on_paste)
        self._btn_reset.clicked.connect(self._on_reset)
        self._update_pending()
        return layout

    def _build_fields(self) -> QtWidgets.QWidget:
        container = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(container)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(4)
        form.setLabelAlignment(QtCore.Qt.AlignRight)

        for name, field_type in self._field_types.items():
            if field_type == FIELD_TYPE_NUMBER:
                widget = QtWidgets.QSpinBox()
                widget.setRange(0, 9999)
                widget.setFixedWidth(60)
                widget.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
                widget.valueChanged.connect(self._update_pending)
            else:
                widget = QtWidgets.QLineEdit()
                widget.setFixedWidth(80)
                widget.setPlaceholderText(name)
                widget.textChanged.connect(self._update_pending)
            widget.installEventFilter(self)
            form.addRow(QtWidgets.QLabel(name.upper() + "  "), widget)
            self._fields[name] = widget
        return container

    # ──────────────────────────────────────────
    # 퍼블릭 API
    # ──────────────────────────────────────────

    def set_fields(self, field_types: Dict[str, str]) -> None:
        """프로젝트의 RULE 정의로 필드를 다시 만듭니다. 값은 초기값이 되며 확정되지 않습니다."""
        if self._fields_container is not None:
            self._fields_slot.removeWidget(self._fields_container)
            self._fields_container.deleteLater()
        self._field_types = dict(field_types)
        self._fields = {}
        self._applied_values = {}
        self._fields_container = self._build_fields()
        self._fields_slot.addWidget(self._fields_container)
        self._update_pending()

    def values(self) -> dict:
        """필드에 입력된 현재 값 (확정 여부와 무관)."""
        return {
            name: widget.value() if isinstance(widget, QtWidgets.QSpinBox) else widget.text()
            for name, widget in self._fields.items()
        }

    @property
    def applied_values(self) -> dict:
        """마지막으로 확정된 값."""
        return dict(self._applied_values)

    def set_values(self, values: dict, apply: bool = False) -> None:
        """values 에 있는 필드만 채웁니다. apply=True 면 바로 확정합니다."""
        for name, widget in self._fields.items():
            if name not in values:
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
            self._update_pending()

    def apply_fields(self) -> None:
        """현재 필드 값을 확정하고 values_applied 를 내보냅니다."""
        self._applied_values = self.values()
        self._update_pending()
        self.values_applied.emit(self.applied_values)

    def source_path(self) -> str:
        return self._source_edit.text()

    def set_source_path(self, path: str, submit: bool = False) -> None:
        """SOURCE 경로를 코드에서 채웁니다 (DCC 연동 등). submit=True 면 바로 파싱을 요청합니다."""
        self._source_edit.setText(path)
        self._source_edit.setCursorPosition(0)
        self._on_source_edited()
        if submit:
            self._submit_source()

    def set_source_valid(self, valid: bool) -> None:
        """MainWindow 가 SOURCE 파싱 결과를 알려줍니다. 성공하면 SOURCE 변경 표시를 해제합니다."""
        if valid:
            self._source_dirty = False
        self._set_source_state("" if valid else "invalid")
        self._update_pending()

    def frame(self) -> int:
        return self._frame_spinbox.value()

    def set_frame(self, frame: int) -> None:
        self._frame_spinbox.setValue(frame)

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
        self._source_dirty = True
        self._set_source_state("")
        self._update_pending()

    def _submit_source(self):
        path = self._source_edit.text().strip()
        if path:
            self.source_submitted.emit(path)

    def _on_set(self):
        if self._source_dirty and self._source_edit.text().strip():
            self._submit_source()
        else:
            self.apply_fields()

    def _on_copy(self):
        QtWidgets.QApplication.clipboard().setText(json.dumps(self.values(), ensure_ascii=False))

    def _on_paste(self):
        try:
            data = json.loads(QtWidgets.QApplication.clipboard().text())
        except (TypeError, ValueError):
            return
        if isinstance(data, dict):
            self.set_values(data, apply=True)

    def _on_reset(self):
        self.set_values({
            name: 0 if ftype == FIELD_TYPE_NUMBER else ""
            for name, ftype in self._field_types.items()
        }, apply=True)

    # ──────────────────────────────────────────
    # 내부 헬퍼
    # ──────────────────────────────────────────

    def _set_source_state(self, state: str) -> None:
        if self._source_edit.property("state") != state:
            self._source_edit.setProperty("state", state)
            repolish(self._source_edit)

    def _update_pending(self, *_):
        fields_pending = self.values() != self._applied_values
        pending = fields_pending or self._source_dirty
        if self._btn_set.property("pending") != pending:
            self._btn_set.setProperty("pending", pending)
            repolish(self._btn_set)
        if self._source_dirty:
            tip = "SOURCE 경로에서 씬넘버를 추출합니다."
        elif fields_pending:
            tip = "변경된 씬넘버를 적용합니다."
        else:
            tip = "적용된 상태입니다."
        self._btn_set.setToolTip(tip)
