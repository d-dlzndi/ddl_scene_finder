# ddl_scene_finder/ui/scene_number_bar.py
"""
상단 씬넘버 입력 바 위젯.

RULE 섹션의 정의에 따라 숫자(QSpinBox) 또는 문자열(QLineEdit) 필드를 동적으로 생성합니다.
SET 버튼을 누르면 현재 값을 dict로 내보내는 시그널을 발생시킵니다.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from third_party.fxgui_bridge import QT_BINDING

if QT_BINDING == "PySide6":
    from PySide6 import QtWidgets, QtCore
else:
    from PySide2 import QtWidgets, QtCore


class SceneNumberBar(QtWidgets.QWidget):
    """
    씬넘버 필드 바.

    Signals:
        values_changed(dict): SET 버튼 클릭 시, 현재 필드값 딕셔너리를 emit.
        frame_changed(int):   FRAME 필드 값 변경 시 emit (필요에 따라 연결).
    """
    values_changed = QtCore.Signal(dict)
    frame_changed = QtCore.Signal(int)

    def __init__(self, rules: dict, settings: dict, parent=None):
        """
        Args:
            rules:    ProjectConfig.rules  (필드명 → 'number' | 'string')
            settings: ProjectConfig.settings (start_frame 등 읽기용)
        """
        super().__init__(parent)
        self._rules = rules    # {'season': 'number', 'episode': 'number', ...}
        self._settings = settings
        self._fields = {}      # 필드명 → QSpinBox | QLineEdit

        self._build_ui()

    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self):
        main_layout = QtWidgets.QHBoxLayout(self)
        main_layout.setContentsMargins(4, 4, 4, 4)
        main_layout.setSpacing(6)

        # ── 왼쪽: RULE 필드 그리드 ──────────────
        field_layout = QtWidgets.QFormLayout()
        field_layout.setSpacing(4)
        field_layout.setLabelAlignment(QtCore.Qt.AlignRight)

        for field_name, field_type in self._rules.items():
            label = QtWidgets.QLabel(field_name.upper() + "  ")

            if field_type == "number":
                widget = QtWidgets.QSpinBox()
                widget.setRange(0, 9999)
                widget.setValue(0)
                widget.setFixedWidth(60)
                widget.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
                widget.valueChanged.connect(self._on_set) #! 추가
            else:
                widget = QtWidgets.QLineEdit()
                widget.setFixedWidth(80)
                widget.setPlaceholderText(field_name)
                widget.textChanged.connect(self._on_set) # returnPressed #! 추가
            
            field_layout.addRow(label, widget)
            self._fields[field_name] = widget

        main_layout.addLayout(field_layout)
        main_layout.addStretch()

        # ── 오른쪽: FRAME + 버튼들 ──────────────
        right_layout = QtWidgets.QVBoxLayout()
        right_layout.setSpacing(4)

        # FRAME SpinBox
        frame_layout = QtWidgets.QHBoxLayout()
        frame_label = QtWidgets.QLabel("FRAME")
        self._frame_spinbox = QtWidgets.QSpinBox()
        self._frame_spinbox.setRange(0, 99999)
        self._frame_spinbox.setValue(int(self._settings.get("default_start_frame", 101)))
        self._frame_spinbox.setFixedWidth(70)
        self._frame_spinbox.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self._frame_spinbox.valueChanged.connect(lambda v: self.frame_changed.emit(v))

        frame_layout.addWidget(frame_label)
        frame_layout.addWidget(self._frame_spinbox)
        right_layout.addLayout(frame_layout)

        # COPY / SET / PASTE / RESET 버튼
        btn_layout = QtWidgets.QGridLayout()
        btn_layout.setSpacing(3)

        self._btn_copy  = QtWidgets.QPushButton("COPY")
        self._btn_set   = QtWidgets.QPushButton("SET")
        self._btn_paste = QtWidgets.QPushButton("PASTE")
        self._btn_reset = QtWidgets.QPushButton("RESET")

        for btn in (self._btn_copy, self._btn_set, self._btn_paste, self._btn_reset):
            btn.setFixedWidth(54)

        btn_layout.addWidget(self._btn_copy,  0, 0)
        btn_layout.addWidget(self._btn_set,   0, 1)
        btn_layout.addWidget(self._btn_paste, 1, 0)
        btn_layout.addWidget(self._btn_reset, 1, 1)

        right_layout.addLayout(btn_layout)
        main_layout.addLayout(right_layout)

        # ── 시그널 연결 ──────────────────────────
        self._btn_set.clicked.connect(self._on_set)
        self._btn_copy.clicked.connect(self._on_copy)
        self._btn_paste.clicked.connect(self._on_paste)
        self._btn_reset.clicked.connect(self._on_reset)

    # ──────────────────────────────────────────
    # 슬롯
    # ──────────────────────────────────────────

    def _on_set(self):
        """현재 필드값을 수집해 values_changed 시그널로 내보냅니다."""
        self.values_changed.emit(self.get_values())
        print("ON_SET : ", self.get_values())

    def _on_copy(self):
        """현재 값을 클립보드에 JSON 형태로 복사합니다."""
        import json
        clipboard = QtWidgets.QApplication.clipboard()
        clipboard.setText(json.dumps(self.get_values(), ensure_ascii=False))

    def _on_paste(self):
        """클립보드에서 JSON 값을 읽어 필드에 붙여넣습니다."""
        import json
        clipboard = QtWidgets.QApplication.clipboard()
        try:
            data = json.loads(clipboard.text())
            print("왜안될까", data) # TODO
            self.set_values(data)
        except (json.JSONDecodeError, TypeError):
            pass  # 유효하지 않은 클립보드는 무시

    def _on_reset(self):
        """모든 필드를 초기값(0 / 빈 문자열)으로 초기화합니다."""
        for name, widget in self._fields.items():
            if isinstance(widget, QtWidgets.QSpinBox):
                widget.setValue(0)
            else:
                widget.setText("")
        self.values_changed.emit(self.get_values())

    # ──────────────────────────────────────────
    # 퍼블릭 API
    # ──────────────────────────────────────────

    def get_values(self) -> dict:
        """현재 모든 필드의 값을 딕셔너리로 반환합니다."""
        result = {}
        for name, widget in self._fields.items():
            if isinstance(widget, QtWidgets.QSpinBox):
                result[name] = widget.value()
            else:
                result[name] = widget.text()
        return result

    def set_values(self, values: dict):
        """딕셔너리 값으로 각 필드를 업데이트합니다."""
        for name, widget in self._fields.items():
            if name not in values:
                continue
            if isinstance(widget, QtWidgets.QSpinBox):
                try:
                    widget.setValue(int(values[name]))
                except (ValueError, TypeError):
                    pass
            else:
                widget.setText(str(values[name]))

    def get_frame(self) -> int:
        return self._frame_spinbox.value()
