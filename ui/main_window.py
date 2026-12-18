# ddl_scene_finder/ui/main_window.py
"""
메인 윈도우.

fxgui FXMainWindow 상속 시 커스터마이징 지점:
  - _customize_fxgui_window(): banner 수정, 메뉴 확장, settings_action 연결
  - _build_fallback_menubar(): fxgui 없을 때 사용하는 자체 메뉴바

레이아웃:
  ┌─ 메뉴바 (fxgui 제공 또는 자체 구성) ────────┐
  ├─ [fxgui 있을 때] Banner (project 선택 드롭다운 포함) ─┤
  ├─ SceneNumberBar ──────────────────────────────┤
  ├─ 스크롤 영역 (PathGroupWidget 목록) ──────────┤
  └─ 상태바 ──────────────────────────────────────┘
"""

from __future__ import annotations  # Python 3.9 이하에서 | 문법 허용

import os
import sys
from typing import Optional

ROOT_PATH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_PATH)

from third_party.fxgui_bridge import QT_BINDING, FXMainWindow, FXGUI_AVAILABLE, apply_stylesheet

if QT_BINDING == "PySide6":
    from PySide6 import QtWidgets, QtCore
else:
    from PySide2 import QtWidgets, QtCore

from core.path_extractor import extract_values_from_path
from core.ini_parser import IniParser, ProjectConfig, find_ini_files
from ui.scene_number_bar import SceneNumberBar
from ui.path_group_widget import PathGroupWidget
from ui.settings_dialog import SettingsDialog, AppSettings

_DEFAULT_CONFIG_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "config", "projects"
)


class MainWindow(FXMainWindow):
    """
    ddl_scene_finder 저장 도우미 메인 윈도우.
    FXMainWindow를 상속받으므로 fxgui 없으면 QMainWindow 동작.
    """

    def __init__(self, 
                 get_file_dir = lambda : ROOT_PATH,
                 get_file_name = lambda : "",
                 config_dir: str = _DEFAULT_CONFIG_DIR, 
                 parent=None):
        # fxgui FXMainWindow 생성자: title, version 등을 여기서 전달합니다.
        if FXGUI_AVAILABLE:
            super().__init__(
                parent=parent,
                title="ddl_scene_finder - 저장 도우미",
                version="0.1.0",
                project="ddl_scene_finder",
            )
        else:
            super().__init__(parent)
            self.setWindowTitle("ddl_scene_finder - 저장 도우미")

        self._settings = AppSettings()
        self._config_dir = config_dir or self._settings.config_dir
        self._parser = IniParser()
        self._project_config: Optional[ProjectConfig] = None
        self._current_values: dict = {}
        
        self._get_file_dir = get_file_dir
        self._get_file_name = get_file_name

        self._build_ui()

        # fxgui 환경에서 배너/메뉴를 정리합니다.
        if FXGUI_AVAILABLE:
            self._customize_fxgui_window()
        else:
            self._build_fallback_menubar()

        self._load_ini_list()

        if self._project_combo.count() > 0:
            self._on_project_changed(0)

    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self):
        """중앙 위젯 레이아웃을 구성합니다. 메뉴바는 건드리지 않습니다."""
        self.setMinimumWidth(320)
        self.resize(720, 600)

        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        root_layout = QtWidgets.QVBoxLayout(central)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(6)

        # fxgui가 없을 때만 자체 드롭다운 바를 중앙 위젯 안에 넣습니다.
        # fxgui 있을 때는 배너 영역에 드롭다운을 삽입합니다. (_customize_fxgui_window)
        self._project_combo = QtWidgets.QComboBox()
        self._project_combo.setMinimumWidth(180)
        self._project_combo.currentIndexChanged.connect(self._on_project_changed)

        if not FXGUI_AVAILABLE:
            top_bar = QtWidgets.QHBoxLayout()
            project_label = QtWidgets.QLabel("CURRENT PROJECT :")
            top_bar.addWidget(project_label)
            top_bar.addWidget(self._project_combo)
            top_bar.addStretch()
            root_layout.addLayout(top_bar)

        # SceneNumberBar 자리 (ini 로드 후 교체)
        self._scene_bar_placeholder = QtWidgets.QWidget()
        self._scene_bar: Optional[SceneNumberBar] = None
        root_layout.addWidget(self._scene_bar_placeholder)
        self._scene_bar_container_layout = root_layout

        separator = QtWidgets.QFrame()
        separator.setFrameShape(QtWidgets.QFrame.HLine)
        separator.setFrameShadow(QtWidgets.QFrame.Sunken)
        root_layout.addWidget(separator)

        # PathGroup 스크롤 영역
        self._scroll_area = QtWidgets.QScrollArea()
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QtWidgets.QFrame.NoFrame)

        self._path_container = QtWidgets.QWidget()
        self._path_layout = QtWidgets.QVBoxLayout(self._path_container)
        self._path_layout.setContentsMargins(0, 0, 0, 0)
        self._path_layout.setSpacing(6)
        self._path_layout.addStretch()

        self._scroll_area.setWidget(self._path_container)
        root_layout.addWidget(self._scroll_area, stretch=1)

        self._status_bar = self.statusBar()

    # ──────────────────────────────────────────
    # fxgui 전용 커스터마이징
    # ──────────────────────────────────────────

    def _customize_fxgui_window(self):
        """
        fxgui FXMainWindow 의 기본 구성을 우리 툴에 맞게 조정합니다.

        1. Banner: "Banner" 텍스트 대신 프로젝트 드롭다운을 삽입합니다.
        2. 메뉴: fxgui가 이미 만든 File/Edit/Window/Help 메뉴를 그대로 씁니다.
                 Option 항목만 File 메뉴에 추가합니다.
        3. settings_action: 기본 비활성 상태를 활성화하고 트리거를 연결합니다.
        """

        # ── 1. Banner 영역에 드롭다운 삽입 ──────
        # set_banner_text("")으로 기본 "Banner" 텍스트를 지우고
        # 배너 레이아웃에 직접 프로젝트 드롭다운 라벨+콤보를 추가합니다.
        self.set_banner_text("")
        if hasattr(self, "banner") and self.banner is not None:
            banner_layout = self.banner.layout()
            if banner_layout is not None:
                label = QtWidgets.QLabel("CURRENT PROJECT :")
                label.setStyleSheet("border: none; color: #aaaaaa;")
                banner_layout.insertWidget(1, label)
                banner_layout.insertWidget(2, self._project_combo)
                # 오른쪽 stretch는 이미 있으므로 추가 불필요

        # ── 2. File 메뉴에 Option 항목 추가 ──────
        # fxgui가 self.main_menu (= File 메뉴) 를 이미 생성해 두었습니다.
        if hasattr(self, "main_menu"):
            self.main_menu.addSeparator()
            reload_action = self.main_menu.addAction("ini 다시 불러오기")
            reload_action.triggered.connect(self._reload_current_ini)

            open_dir_action = self.main_menu.addAction("프로젝트 폴더 열기")
            open_dir_action.triggered.connect(self._open_config_dir)

        # ── 3. Edit > Settings 활성화 ─────────────
        # fxgui가 self.settings_action 을 이미 만들고 Edit 메뉴에 붙여뒀습니다.
        # enable=False 상태이므로 활성화하고 트리거만 연결합니다.
        if hasattr(self, "settings_action"):
            self.settings_action.setEnabled(True)
            self.settings_action.triggered.connect(self._open_settings)

    def _build_fallback_menubar(self):
        """fxgui 없을 때 사용하는 자체 메뉴바."""
        menubar = self.menuBar()

        file_menu = menubar.addMenu("File")
        reload_action = file_menu.addAction("ini 다시 불러오기")
        reload_action.triggered.connect(self._reload_current_ini)
        open_dir_action = file_menu.addAction("프로젝트 폴더 열기")
        open_dir_action.triggered.connect(self._open_config_dir)
        file_menu.addSeparator()
        quit_action = file_menu.addAction("종료")
        quit_action.triggered.connect(self.close)

        edit_menu = menubar.addMenu("Edit")
        settings_action = edit_menu.addAction("Settings")
        settings_action.triggered.connect(self._open_settings)

        help_menu = menubar.addMenu("Help")
        about_action = help_menu.addAction("버전 정보")
        about_action.triggered.connect(self._show_about)

    # ──────────────────────────────────────────
    # ini 로드 / 스위칭
    # ──────────────────────────────────────────

    def _load_ini_list(self):
        self._project_combo.blockSignals(True)
        self._project_combo.clear()

        ini_files = find_ini_files(self._config_dir)
        for path in ini_files:
            display_name = os.path.splitext(os.path.basename(path))[0]
            self._project_combo.addItem(display_name, userData=path)

        self._project_combo.blockSignals(False)

    def _on_project_changed(self, index: int):
        ini_path = self._project_combo.itemData(index)
        if not ini_path:
            return
        self._load_ini(ini_path)

    def _load_ini(self, ini_path: str):
        try:
            config = self._parser.load(ini_path)
        except Exception as e:
            self.statusBar().showMessage(f"ini 로드 실패: {e}")
            return

        self._project_config = config
        self.setWindowTitle(f"ddl_scene_finder - {config.title}")

        self._rebuild_scene_bar(config)
        self._rebuild_path_groups(config)
        
        self._current_values = self._extract_values_from_path_and_name()
        self._scene_bar.set_values(self._current_values)
        
        self.statusBar().showMessage(f"로드 완료: {os.path.basename(ini_path)}")

    def _extract_values_from_path_and_name(self):
        """
        경로 / 파일명에서 이름을 추측.
        """
        
        by_path = extract_values_from_path(
            os.path.dirname(self._get_file_dir()),
            self._project_config,
            self._current_values,
        )
        print(by_path)
        # by_name = extract_values_from_path(
        #     self._get_file_name().rsplit('.', 1)[0],
        #     self._project_config,
        #     self._current_values,
        # )
        # print(by_name)
        return by_path#  or by_name

    def _reload_current_ini(self):
        self._on_project_changed(self._project_combo.currentIndex())

    def _open_config_dir(self):
        import subprocess
        if sys.platform == "win32":
            os.startfile(self._config_dir)
        elif sys.platform == "darwin":
            subprocess.run(["open", self._config_dir])
        else:
            subprocess.run(["xdg-open", self._config_dir])

    # ──────────────────────────────────────────
    # 동적 UI 재구성
    # ──────────────────────────────────────────

    def _rebuild_scene_bar(self, config: ProjectConfig):
        layout = self._scene_bar_container_layout

        if self._scene_bar is not None:
            layout.removeWidget(self._scene_bar)
            self._scene_bar.deleteLater()
        else:
            layout.removeWidget(self._scene_bar_placeholder)
            self._scene_bar_placeholder.deleteLater()

        self._scene_bar = SceneNumberBar(
            rules=config.rules,
            settings=config.settings,
            parent=self,
        )
        self._scene_bar.values_changed.connect(self._on_values_changed)

        # fxgui 있을 때는 중앙 위젯 첫 번째 자리에 삽입
        layout.insertWidget(0, self._scene_bar)
        self._current_values = self._scene_bar.get_values()

    def _rebuild_path_groups(self, config: ProjectConfig):
        while self._path_layout.count() > 1:
            item = self._path_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for path_entry in config.paths:
            group = PathGroupWidget(
                path_entry=path_entry,
                auto_copy=config.auto_copy,
                parent=self,
            )
            group.status_message.connect(self.statusBar().showMessage)
            self._path_layout.insertWidget(self._path_layout.count() - 1, group)

        self._refresh_all_groups(self._current_values)

    # ──────────────────────────────────────────
    # 경로 갱신
    # ──────────────────────────────────────────

    def _on_values_changed(self, values: dict):
        self._current_values = values
        self._refresh_all_groups(values)

    def _refresh_all_groups(self, values: dict):
        for i in range(self._path_layout.count()):
            item = self._path_layout.itemAt(i)
            if item and isinstance(item.widget(), PathGroupWidget):
                item.widget().refresh(values)

    # ──────────────────────────────────────────
    # 슬롯
    # ──────────────────────────────────────────

    def _open_settings(self):
        """Settings 다이얼로그를 열고, 변경 사항을 즉시 반영합니다."""
        dlg = SettingsDialog(self._settings, parent=self)
        if dlg.exec_():
            # 설정 적용: config_dir 변경 시 ini 목록 새로고침
            new_dir = self._settings.config_dir
            if new_dir != self._config_dir and os.path.isdir(new_dir):
                self._config_dir = new_dir
                self._load_ini_list()
                if self._project_combo.count() > 0:
                    self._on_project_changed(0)

    def _show_about(self):
        QtWidgets.QMessageBox.information(
            self, "버전 정보",
            "ddl_scene_finder - 저장 도우미\nver.0.1.0\n\nStandalone / Maya / Houdini 지원"
        )

    def apply_settings(self, settings: AppSettings):
        """외부(launcher 등)에서 settings를 강제 적용할 때 사용합니다."""
        self._settings = settings
        if os.path.isdir(settings.config_dir):
            self._config_dir = settings.config_dir
            self._load_ini_list()
