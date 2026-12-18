# ddl_scene_finder/ui/settings_dialog.py
"""
Settings 다이얼로그.

Edit > Settings 메뉴 또는 fxgui의 settings_action 에 연결합니다.
설정값은 config/settings.ini 파일에 저장됩니다.

저장 항목:
    [GENERAL]
    config_dir     = ini 프로젝트 파일 디렉토리 경로
    auto_copy      = yes | no  (경로 SET 시 자동 클립보드 복사)
    theme          = dark | light  (fxgui 사용 시)

사용 예:
    from ui.settings_dialog import SettingsDialog, AppSettings

    settings = AppSettings()
    dialog = SettingsDialog(settings, parent=self)
    if dialog.exec_():
        # 사용자가 OK를 눌렀을 때
        self.apply_settings(settings)
"""

import os
import configparser

from third_party.fxgui_bridge import QT_BINDING, FXGUI_AVAILABLE

if QT_BINDING == "PySide6":
    from PySide6 import QtWidgets, QtCore
else:
    from PySide2 import QtWidgets, QtCore

# settings.ini 기본 저장 위치
_DEFAULT_SETTINGS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "config", "settings.ini"
)


# ──────────────────────────────────────────────
# 설정 데이터 모델
# ──────────────────────────────────────────────

class AppSettings:
    """
    config/settings.ini 를 읽고 쓰는 단순 래퍼.
    Qt 의존성 없음.

    Examples:
        settings = AppSettings()
        print(settings.config_dir)
        settings.auto_copy = False
        settings.save()
    """

    def __init__(self, path: str = _DEFAULT_SETTINGS_PATH):
        self._path = path
        self._parser = configparser.ConfigParser()
        self._parser.optionxform = str

        # 기본값
        self.config_dir: str = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "config", "projects"
        )
        self.auto_copy: bool = True
        self.theme: str = "dark"

        self.load()

    def load(self) -> None:
        """파일이 있으면 읽어옵니다. 없으면 기본값 유지."""
        if not os.path.isfile(self._path):
            return
        self._parser.read(self._path, encoding="utf-8")
        general = self._parser["GENERAL"] if "GENERAL" in self._parser else {}
        self.config_dir = general.get("config_dir", self.config_dir)
        self.auto_copy = general.get("auto_copy", "yes").lower() == "yes"
        self.theme = general.get("theme", "dark")

    def save(self) -> None:
        """현재 값을 settings.ini 에 저장합니다."""
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        self._parser["GENERAL"] = {
            "config_dir": self.config_dir,
            "auto_copy": "yes" if self.auto_copy else "no",
            "theme": self.theme,
        }
        with open(self._path, "w", encoding="utf-8") as f:
            self._parser.write(f)


# ──────────────────────────────────────────────
# Settings 다이얼로그
# ──────────────────────────────────────────────

class SettingsDialog(QtWidgets.QDialog):
    """
    설정 편집 다이얼로그.

    OK를 누르면 AppSettings 인스턴스에 값을 반영하고 저장합니다.
    Cancel을 누르면 아무 것도 변경하지 않습니다.

    Examples:
        settings = AppSettings()
        dlg = SettingsDialog(settings, parent=main_window)
        if dlg.exec_():
            # settings 객체가 이미 업데이트/저장 완료됨
            main_window.apply_settings(settings)
    """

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

        # ── General 섹션 ──────────────────────────
        general_group = QtWidgets.QGroupBox("General")
        general_layout = QtWidgets.QFormLayout(general_group)
        general_layout.setSpacing(8)

        # 프로젝트 ini 디렉토리
        dir_row = QtWidgets.QHBoxLayout()
        self._config_dir_edit = QtWidgets.QLineEdit()
        self._config_dir_edit.setPlaceholderText("프로젝트 ini 파일 디렉토리 경로")
        browse_btn = QtWidgets.QPushButton("...")
        browse_btn.setFixedWidth(30)
        browse_btn.clicked.connect(self._browse_config_dir)
        dir_row.addWidget(self._config_dir_edit)
        dir_row.addWidget(browse_btn)
        general_layout.addRow("프로젝트 경로:", dir_row)

        # 자동 복사 옵션
        self._auto_copy_check = QtWidgets.QCheckBox("경로 SET 시 자동 클립보드 복사")
        general_layout.addRow("자동 복사:", self._auto_copy_check)

        layout.addWidget(general_group)

        # ── 테마 섹션 (fxgui 있을 때만) ──────────
        if FXGUI_AVAILABLE:
            theme_group = QtWidgets.QGroupBox("테마 (fxgui)")
            theme_layout = QtWidgets.QFormLayout(theme_group)
            self._theme_combo = QtWidgets.QComboBox()

            try:
                from fxgui import fxstyle
                available = fxstyle.get_available_themes()
            except Exception:
                available = ["dark", "light"]

            for t in available:
                self._theme_combo.addItem(t.title().replace("_", " "), userData=t)
            theme_layout.addRow("테마:", self._theme_combo)
            layout.addWidget(theme_group)
        else:
            self._theme_combo = None

        # ── 버튼 ─────────────────────────────────
        btn_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        btn_box.accepted.connect(self._on_ok)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

    def _load_current_values(self):
        """현재 settings 값을 위젯에 반영합니다."""
        self._config_dir_edit.setText(self._settings.config_dir)
        self._auto_copy_check.setChecked(self._settings.auto_copy)

        if self._theme_combo is not None:
            idx = self._theme_combo.findData(self._settings.theme)
            if idx >= 0:
                self._theme_combo.setCurrentIndex(idx)

    def _browse_config_dir(self):
        """디렉토리 선택 다이얼로그를 엽니다."""
        current = self._config_dir_edit.text()
        start = current if os.path.isdir(current) else os.path.expanduser("~")
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "프로젝트 ini 디렉토리 선택", start
        )
        if path:
            self._config_dir_edit.setText(path)

    def _on_ok(self):
        """값을 AppSettings에 저장하고 다이얼로그를 닫습니다."""
        self._settings.config_dir = self._config_dir_edit.text().strip()
        self._settings.auto_copy = self._auto_copy_check.isChecked()

        if self._theme_combo is not None:
            self._settings.theme = self._theme_combo.currentData() or "dark"

        self._settings.save()

        # fxgui 테마 즉시 적용
        if FXGUI_AVAILABLE and self._theme_combo is not None:
            try:
                from fxgui import fxstyle
                fxstyle.apply_theme(self.parent(), theme=self._settings.theme)
            except Exception:
                pass

        self.accept()
