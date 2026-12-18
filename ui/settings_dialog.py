# ddl_scene_finder/ui/settings_dialog.py
"""
Settings 다이얼로그. 값은 AppSettings(config/settings.ini) 에 저장됩니다.

    settings = AppSettings()
    if exec_dialog(SettingsDialog(settings, parent=self)):
        ...  # settings 객체는 이미 갱신/저장된 상태
"""

from __future__ import annotations

import os

from third_party.fxgui_bridge import FXGUI_AVAILABLE, QtWidgets, exec_dialog
from core.app_settings import (
    AppSettings,
    DCC_MISMATCH_FILL,
    DCC_MISMATCH_IGNORE,
    DCC_MISMATCH_SWITCH,
    DCC_REFRESH_INTERVAL_RANGE,
    DEFAULT_DCC_REGISTRY_PATH,
    INITIAL_VALUES_LAST,
    INITIAL_VALUES_ZERO,
)

__all__ = ["AppSettings", "SettingsDialog", "exec_dialog"]

_INITIAL_VALUE_CHOICES = (
    (INITIAL_VALUES_ZERO, "초기값 (0)"),
    (INITIAL_VALUES_LAST, "마지막으로 SET 한 값"),
)

_DCC_MISMATCH_CHOICES = (
    (DCC_MISMATCH_IGNORE, "무시하고 알림"),
    (DCC_MISMATCH_SWITCH, "맞는 다른 프로젝트로 전환"),
    (DCC_MISMATCH_FILL, "SOURCE 에만 입력 (SET 안 함)"),
)


class SettingsDialog(QtWidgets.QDialog):
    """OK → AppSettings 갱신 후 저장. Cancel → 변경 없음."""

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle("Settings")
        self.setMinimumWidth(480)
        self._build_ui()
        self._load_current_values()

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 12)

        general_group = QtWidgets.QGroupBox("General")
        form = QtWidgets.QFormLayout(general_group)
        form.setSpacing(8)

        dir_row = QtWidgets.QHBoxLayout()
        self._config_dir_edit = QtWidgets.QLineEdit()
        self._config_dir_edit.setPlaceholderText("프로젝트 ini 파일 디렉토리 경로")
        browse_btn = QtWidgets.QPushButton("...")
        browse_btn.setFixedWidth(30)
        browse_btn.clicked.connect(self._browse_config_dir)
        dir_row.addWidget(self._config_dir_edit)
        dir_row.addWidget(browse_btn)
        form.addRow("프로젝트 경로:", dir_row)

        self._initial_values_combo = QtWidgets.QComboBox()
        for mode, label in _INITIAL_VALUE_CHOICES:
            self._initial_values_combo.addItem(label, userData=mode)
        form.addRow("시작 시 씬넘버:", self._initial_values_combo)

        self._auto_copy_check = QtWidgets.QCheckBox("CREATE 로 폴더 생성 시 경로를 클립보드에 복사")
        self._auto_copy_check.setToolTip(
            "프로젝트 ini 에 default_auto_copy_file_path 가 있으면 그 값이 우선합니다."
        )
        form.addRow("자동 복사:", self._auto_copy_check)

        layout.addWidget(general_group)
        layout.addWidget(self._build_dcc_group())

        self._theme_combo = None
        if FXGUI_AVAILABLE:
            layout.addWidget(self._build_theme_group())

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _build_dcc_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("DCC 창 추적 (standalone)")
        form = QtWidgets.QFormLayout(group)
        form.setSpacing(8)

        self._dcc_enabled_check = QtWidgets.QCheckBox("DCC 창을 선택하면 그 씬 파일로 씬넘버 채우기")
        form.addRow("사용:", self._dcc_enabled_check)

        self._dcc_mismatch_combo = QtWidgets.QComboBox()
        for mode, label in _DCC_MISMATCH_CHOICES:
            self._dcc_mismatch_combo.addItem(label, userData=mode)
        form.addRow("프로젝트와 맞지 않을 때:", self._dcc_mismatch_combo)

        refresh_row = QtWidgets.QHBoxLayout()
        self._dcc_refresh_check = QtWidgets.QCheckBox("마지막 DCC 창 제목을 주기적으로 다시 읽기")
        self._dcc_refresh_check.setToolTip(
            "끄면 DCC 창을 선택하는 순간에만 제목을 읽습니다.\n"
            "켜면 DCC 창이 뒤에 있어도 다른 이름으로 저장 / 다른 씬 열기를 반영합니다."
        )
        self._dcc_interval_spin = QtWidgets.QSpinBox()
        self._dcc_interval_spin.setRange(*DCC_REFRESH_INTERVAL_RANGE)
        self._dcc_interval_spin.setSuffix(" 초")
        self._dcc_refresh_check.toggled.connect(self._dcc_interval_spin.setEnabled)
        refresh_row.addWidget(self._dcc_refresh_check)
        refresh_row.addWidget(self._dcc_interval_spin)
        refresh_row.addStretch()
        form.addRow("자동 반복:", refresh_row)

        edit_registry_btn = QtWidgets.QPushButton("인식할 프로그램 목록 편집 (dcc.ini)")
        edit_registry_btn.clicked.connect(self._open_dcc_registry)
        form.addRow("", edit_registry_btn)

        self._dcc_enabled_check.toggled.connect(self._update_dcc_enabled)
        return group

    def _update_dcc_enabled(self, enabled: bool) -> None:
        self._dcc_mismatch_combo.setEnabled(enabled)
        self._dcc_refresh_check.setEnabled(enabled)
        self._dcc_interval_spin.setEnabled(enabled and self._dcc_refresh_check.isChecked())

    def _open_dcc_registry(self) -> None:
        try:
            os.startfile(DEFAULT_DCC_REGISTRY_PATH)  # 저장하면 다음 DCC 선택 때 다시 읽습니다.
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "열기 실패", f"{DEFAULT_DCC_REGISTRY_PATH}\n{e}")

    def _build_theme_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("테마 (fxgui)")
        form = QtWidgets.QFormLayout(group)
        self._theme_combo = QtWidgets.QComboBox()
        try:
            from fxgui import fxstyle
            themes = fxstyle.get_available_themes()
        except Exception:
            themes = ["dark", "light"]
        for theme in themes:
            self._theme_combo.addItem(theme.title().replace("_", " "), userData=theme)
        form.addRow("테마:", self._theme_combo)
        return group

    def _load_current_values(self):
        self._config_dir_edit.setText(self._settings.config_dir)
        self._auto_copy_check.setChecked(self._settings.auto_copy)
        _select_by_data(self._initial_values_combo, self._settings.initial_values)
        self._dcc_enabled_check.setChecked(self._settings.dcc_enabled)
        _select_by_data(self._dcc_mismatch_combo, self._settings.dcc_mismatch)
        self._dcc_refresh_check.setChecked(self._settings.dcc_auto_refresh)
        self._dcc_interval_spin.setValue(self._settings.dcc_auto_refresh_interval)
        self._update_dcc_enabled(self._settings.dcc_enabled)
        if self._theme_combo is not None:
            _select_by_data(self._theme_combo, self._settings.theme)

    def _browse_config_dir(self):
        current = self._config_dir_edit.text()
        start = current if os.path.isdir(current) else os.path.expanduser("~")
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "프로젝트 ini 디렉토리 선택", start)
        if path:
            self._config_dir_edit.setText(os.path.normpath(path))

    def _on_ok(self):
        self._settings.config_dir = self._config_dir_edit.text().strip()
        self._settings.auto_copy = self._auto_copy_check.isChecked()
        self._settings.initial_values = self._initial_values_combo.currentData()
        self._settings.dcc_enabled = self._dcc_enabled_check.isChecked()
        self._settings.dcc_mismatch = self._dcc_mismatch_combo.currentData()
        self._settings.dcc_auto_refresh = self._dcc_refresh_check.isChecked()
        self._settings.dcc_auto_refresh_interval = self._dcc_interval_spin.value()
        if self._theme_combo is not None:
            self._settings.theme = self._theme_combo.currentData() or "dark"
            try:
                from fxgui import fxstyle
                fxstyle.apply_theme(self.parent(), theme=self._settings.theme)
            except Exception:
                pass
        self._settings.save()
        self.accept()


def _select_by_data(combo: QtWidgets.QComboBox, data) -> None:
    index = combo.findData(data)
    if index >= 0:
        combo.setCurrentIndex(index)
