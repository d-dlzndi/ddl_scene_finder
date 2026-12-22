# ddl_scene_finder/ui/main_window.py
"""
메인 윈도우.

  ┌─ 메뉴바 / 툴바 (fxgui 제공 또는 자체 구성) ──────────┐
  ├─ SOURCE 줄 (항상 어두운 띠): 경로 + DCC 락 ─────────┤
  ├─ SceneNumberBar: CURRENT PROJECT + 씬넘버 필드 ──────┤
  ├─ 스크롤 영역: PathGroupWidget × PATH 섹션 ───────────┤
  └─ 상태바 ─────────────────────────────────────────────┘

데이터 흐름:
  SOURCE 경로 ─(source_submitted)→ extract_values() ─→ SceneNumberBar.set_values(apply=True)
  SceneNumberBar ─(values_applied)→ PathGroupWidget.update_values() ─→ PathExistenceChecker
  PathExistenceChecker ─(checked)→ PathGroupWidget.apply_existence()
  툴바 홈 아이콘 (F5)          → 씬넘버는 그대로, 경로 존재 여부만 다시 확인
  툴바 새로고침 아이콘 (Alt+Home) → 씬넘버를 초기값으로 SET
  SET 할 때마다 (프로젝트, SOURCE, 씬넘버)를 History 에 쌓고 툴바 뒤로 / 앞으로 (Alt+←/→)로 이동
  DCC 창 추적 (standalone): DCC 창 선택 ─(scene_detected)→ 락이 아니면 SOURCE 에 넣고 SET
  NOTE (PROJECT 아래): 잠금을 풀어 수정 → 잠글 때 / 프로젝트 전환 / 창 닫기 때 ini [SETTING] note 에 저장
  File > Check for Updates: 백그라운드 스레드에서 GitHub 최신 릴리스 확인 ─(update_checked)→ 결과 창
    → [업데이트 설치] (빌드본만): 스레드에서 다운로드 / 체크섬 검사 / 압축 해제 ─(update_progress)→ 진행 창
      ─(update_prepared)→ 설치기 실행 후 앱 종료 → 설치기가 exe + _internal 교체 후 다시 실행
"""

from __future__ import annotations

import contextlib
import os
import threading
from typing import Callable, FrozenSet, List, Optional, Tuple

from third_party.fxgui_bridge import (
    FXGUI_AVAILABLE,
    SOURCE_STRIP_STYLESHEET,
    STATUS_INFO,
    STATUS_SUCCESS,
    STATUS_WARNING,
    FXMainWindow,
    QtCore,
    QtGui,
    QtWidgets,
    connect_theme_changed,
    exec_dialog,
    set_theme_icon,
    show_status,
    tool_stylesheet,
)
from core.app_settings import (
    DCC_MISMATCH_FILL,
    DCC_MISMATCH_SWITCH,
    DEFAULT_CONFIG_DIR,
    DEFAULT_DCC_REGISTRY_PATH,
    APP_ICON_PATH,
    AppSettings,
    AppState,
)
from core.history import History, HistoryEntry
from core.version import APP_VERSION
from core.ini_parser import ProjectConfig, find_ini_files, load_project_config, project_display_label
from core.update_checker import UpdateCheckError, UpdateCheckResult, check_for_update
from core.update_installer import (
    PHASE_DOWNLOAD,
    PreparedUpdate,
    UpdateCancelled,
    UpdateInstallError,
    install_blocker,
    launch_updater,
    prepare_update,
)
from core.path_extractor import extract_values
from core.project_note import save_project_note
from ui.dcc_registry_dialog import DccRegistryDialog
from ui.dcc_tracker import DccTracker, DccTrackWidget
from ui.path_checker import PathExistenceChecker
from ui.path_group_widget import PathGroupWidget, open_in_file_browser
from ui.project_editor_dialog import ProjectEditorDialog
from ui.project_note_widget import ProjectNoteWidget
from ui.scene_number_bar import SceneNumberBar
from ui.settings_dialog import SettingsDialog
from core.update_checker import GITHUB_URL

APP_NAME = "DDL Scene Finder"
APP_COMPANY = "D-DL"

# launchers 가 import 하는 이름 (하위 호환)
_DEFAULT_CONFIG_DIR = DEFAULT_CONFIG_DIR


class MainWindow(FXMainWindow):
    """씬넘버 → 관련 폴더 경로 탐색 툴. fxgui 가 없으면 QMainWindow 로 동작합니다."""

    # 업데이트 확인 결과 (워커 스레드 → UI 스레드). (UpdateCheckResult 또는 오류 메시지 str)
    update_checked = QtCore.Signal(object)
    update_progress = QtCore.Signal(str, int, int)   # 단계, 진행량, 전체량
    update_prepared = QtCore.Signal(object)          # PreparedUpdate 또는 오류 메시지(str) / 취소(None)

    def __init__(
        self,
        get_file_dir: Optional[Callable[[], str]] = None,
        get_file_name: Optional[Callable[[], str]] = None,
        config_dir: Optional[str] = None,
        parent=None,
        track_dcc_windows: bool = False,
    ):
        """
        Args:
            get_file_dir:  현재 씬 파일 경로(또는 폴더)를 돌려주는 함수. 있으면 시작 시 SOURCE 로 사용.
            get_file_name: 현재 씬 파일 이름을 돌려주는 함수 (get_file_dir 가 폴더만 줄 때 보완).
            config_dir:    프로젝트 ini 디렉토리. None 이면 Settings 의 경로를 사용합니다.
            parent:        DCC 메인 윈도우 등
            track_dcc_windows: True 면 다른 DCC 창 제목으로 현재 씬을 읽습니다. (standalone 전용,
                               Settings 에서 끌 수 있음. DCC 안에서 실행할 때는 False)
        """
        title = f"{APP_NAME} - 씬 폴더 탐색기"
        if FXGUI_AVAILABLE:
            super().__init__(
                parent=parent, 
                title=title, 
                version=APP_VERSION, 
                project=APP_NAME, 
                icon=APP_ICON_PATH or None,
                documentation=GITHUB_URL,
                company=APP_COMPANY
            )
        else:
            super().__init__(parent)
            self.setWindowTitle(title)
            if APP_ICON_PATH:
                self.setWindowIcon(QtGui.QIcon(APP_ICON_PATH))

        self._settings = AppSettings()
        self._state = AppState()
        self._config_dir = config_dir if config_dir and os.path.isdir(config_dir) \
            else self._settings.resolved_config_dir
        self._config: Optional[ProjectConfig] = None
        self._groups: List[PathGroupWidget] = []
        self._get_file_dir = get_file_dir
        self._get_file_name = get_file_name

        self._history = History()
        self._restoring_history = False         # 이력 이동 중에는 새 이력을 쌓지 않음
        self._next_matched_rules: FrozenSet[str] = frozenset()  # 다음 확정에 표시할 일치 rule
        self._back_action: Optional[QtGui.QAction] = None
        self._forward_action: Optional[QtGui.QAction] = None

        self._checker = PathExistenceChecker(parent=self)
        self._checker.checked.connect(self._on_path_checked)

        self._dcc_tracker: Optional[DccTracker] = None
        self._dcc_widget: Optional[DccTrackWidget] = None
        self._pending_dcc_scene: Optional[Tuple[str, str]] = None  # 락 중에 감지된 (경로, DCC 이름)

        self._update_actions: List[QtGui.QAction] = []
        self._checking_update = False
        self.update_checked.connect(self._on_update_checked)
        self.update_progress.connect(self._on_update_progress)
        self.update_prepared.connect(self._on_update_prepared)
        self._update_cancel = threading.Event()
        self._update_progress_dialog: Optional[QtWidgets.QProgressDialog] = None

        self._build_ui()
        if FXGUI_AVAILABLE:
            self._customize_fxgui_window()
        else:
            self._build_fallback_menubar()

        self._populate_project_combo(select_key=self._state.last_project)
        self._load_initial_project()

        if track_dcc_windows and DccTracker.is_supported():
            self._setup_dcc_tracking()

    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self):
        self.setMinimumWidth(320)
        self.resize(760, 640)

        central = self._central = QtWidgets.QWidget()
        # fxgui 는 테마 전환 시 창 스타일시트를 다시 쓰므로 툴 전용 스타일은 중앙 위젯에 둡니다.
        # 흐린 글자 색이 테마 밝기에 따라 다르므로 테마가 바뀌면 다시 적용합니다.
        self._apply_tool_stylesheet()
        connect_theme_changed(self._apply_tool_stylesheet)
        self.setCentralWidget(central)
        outer = QtWidgets.QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # SOURCE 입력란은 맨 위 어두운 띠에, 씬넘버 바에는 프로젝트 선택을 둡니다.
        self._scene_bar = SceneNumberBar(parent=self, embed_source=False)
        self._scene_bar.values_applied.connect(self._on_values_applied)
        self._scene_bar.source_submitted.connect(self._on_source_submitted)
        source_strip = QtWidgets.QFrame()
        source_strip.setObjectName("sourceStrip")
        source_strip.setStyleSheet(SOURCE_STRIP_STYLESHEET)
        strip_layout = QtWidgets.QHBoxLayout(source_strip)
        strip_layout.setContentsMargins(10, 7, 10, 7)
        strip_layout.addWidget(self._scene_bar.source_widget)
        outer.addWidget(source_strip)

        body = QtWidgets.QWidget()
        outer.addWidget(body, stretch=1)
        root = QtWidgets.QVBoxLayout(body)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        self._project_combo = QtWidgets.QComboBox()
        self._project_combo.setMinimumWidth(180)
        self._project_combo.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        self._project_combo.currentIndexChanged.connect(self._on_project_changed)
        project_row = QtWidgets.QWidget()
        project_layout = QtWidgets.QHBoxLayout(project_row)
        project_layout.setContentsMargins(0, 0, 0, 0)
        edit_projects_btn = QtWidgets.QToolButton()
        set_theme_icon(edit_projects_btn, "edit", fallback_text="✎")
        edit_projects_btn.setToolTip("프로젝트 편집...")
        edit_projects_btn.clicked.connect(self._open_project_editor)
        project_layout.addWidget(QtWidgets.QLabel("PROJECT :"))
        project_layout.addWidget(self._project_combo)
        project_layout.addWidget(edit_projects_btn)
        project_layout.setStretch(1, 1)
        self._note_widget = ProjectNoteWidget()
        self._note_widget.commit_requested.connect(self._save_project_note)
        self._note_widget.set_editor_height(self._state.note_height)
        self._note_widget.height_changed.connect(self._on_note_height_changed)
        header = QtWidgets.QWidget()
        header_layout = QtWidgets.QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(6)
        header_layout.addWidget(project_row)
        header_layout.addWidget(self._note_widget, stretch=1)
        self._scene_bar.set_header_widget(header)
        root.addWidget(self._scene_bar)

        separator = QtWidgets.QFrame()
        separator.setFrameShape(QtWidgets.QFrame.HLine)
        separator.setFrameShadow(QtWidgets.QFrame.Sunken)
        root.addWidget(separator)

        scroll_area = QtWidgets.QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QtWidgets.QFrame.NoFrame)
        path_container = QtWidgets.QWidget()
        self._path_layout = QtWidgets.QVBoxLayout(path_container)
        self._path_layout.setContentsMargins(0, 0, 0, 0)
        self._path_layout.setSpacing(6)
        self._path_layout.addStretch()
        scroll_area.setWidget(path_container)
        root.addWidget(scroll_area, stretch=1)

    def _apply_tool_stylesheet(self, *_) -> None:
        self._central.setStyleSheet(tool_stylesheet())

    def _customize_fxgui_window(self):
        """fxgui FXMainWindow 기본 구성(배너, 메뉴, 툴바)을 툴에 맞게 연결합니다."""
        if getattr(self, "banner", None) is not None:
            self.hide_banner()  # SOURCE 줄이 배너 자리를 대신합니다.

        if hasattr(self, "main_menu"):
            self.main_menu.addSeparator()
            self.main_menu.addAction("프로젝트 편집...", self._open_project_editor)
            self.main_menu.addAction("ini 다시 불러오기", self._reload_current_project)
            self.main_menu.addAction("프로젝트 폴더 열기", self._open_config_dir)
            self.main_menu.addAction("DCC 프로그램 목록...", self._open_dcc_registry)

        # 툴바: 홈 아이콘 = 경로 다시 확인, 새로고침 아이콘 = 씬넘버 초기화 (사용자 요청으로 서로 바꿈)
        if hasattr(self, "home_action"):
            self._setup_recheck_action(self.home_action)

        if hasattr(self, "check_updates_action"):
            self._setup_update_action(self.check_updates_action)

        # fxgui 기본 File 메뉴의 Hide / Hide Others 는 macOS 식 '앱 숨기기' 항목이라 쓰지 않음 (사용자 요청으로 제거)
        for name in ("hide_action", "hide_others_action"):
            action = getattr(self, name, None)
            if action is not None:
                self.main_menu.removeAction(action)
                action.setShortcut(QtGui.QKeySequence())

        if hasattr(self, "settings_action"):
            self.settings_action.setEnabled(True)
            self.settings_action.triggered.connect(self._open_settings)

        if hasattr(self, "refresh_action"):
            self.refresh_action.setShortcuts([])  # fxgui 기본 Ctrl+Alt+R 제거 (단축키는 기능을 따라감)
            self._setup_home_action(self.refresh_action)

        if hasattr(self, "previous_action") and hasattr(self, "next_action"):
            self._setup_history_actions(self.previous_action, self.next_action)

    def _setup_home_action(self, action) -> None:
        action.setEnabled(True)
        action.setToolTip("씬넘버를 초기값으로 (Alt+Home)")
        action.setShortcut(QtGui.QKeySequence("Alt+Home"))
        action.triggered.connect(self.go_home)

    def _setup_recheck_action(self, action) -> None:
        action.setEnabled(True)
        action.setToolTip("경로 존재 여부 다시 확인 (F5)")
        action.setShortcuts([QtGui.QKeySequence("F5"), QtGui.QKeySequence("Ctrl+Alt+R")])
        action.triggered.connect(self.recheck_paths)

    def _setup_history_actions(self, back_action, forward_action) -> None:
        self._back_action, self._forward_action = back_action, forward_action
        back_action.setToolTip("이전 SET 상태로 (Alt+←)")
        forward_action.setToolTip("다음 SET 상태로 (Alt+→)")
        back_action.setShortcut(QtGui.QKeySequence("Alt+Left"))
        forward_action.setShortcut(QtGui.QKeySequence("Alt+Right"))
        back_action.triggered.connect(self.go_back)
        forward_action.triggered.connect(self.go_forward)
        self._update_history_actions()

    def _build_fallback_menubar(self):
        menubar = self.menuBar()

        file_menu = menubar.addMenu("File")
        file_menu.addAction("프로젝트 폴더 열기", self._open_config_dir)
        self._setup_recheck_action(file_menu.addAction("경로 다시 확인"))
        file_menu.addSeparator()
        file_menu.addAction("종료", self.close)

        edit_menu = menubar.addMenu("Edit")
        edit_menu.addAction("ini 다시 불러오기", self._reload_current_project)
        edit_menu.addAction("프로젝트 편집...", self._open_project_editor)
        edit_menu.addAction("DCC 프로그램 목록...", self._open_dcc_registry)
        edit_menu.addAction("Settings", self._open_settings)

        go_menu = menubar.addMenu("Go")
        self._setup_home_action(go_menu.addAction("홈"))
        self._setup_history_actions(go_menu.addAction("뒤로"), go_menu.addAction("앞으로"))

        help_menu = menubar.addMenu("Help")
        self._setup_update_action(help_menu.addAction("업데이트 확인..."))
        help_menu.addAction("버전 정보", self._show_about)

    # ──────────────────────────────────────────
    # 프로젝트 로드
    # ──────────────────────────────────────────

    def _populate_project_combo(self, select_key: Optional[str] = None) -> None:
        """ini 목록으로 드롭다운을 채웁니다. 시그널은 내보내지 않습니다."""
        combo = self._project_combo
        combo.blockSignals(True)
        try:
            combo.clear()
            for path in find_ini_files(self._config_dir):
                combo.addItem(project_display_label(path), userData=path)
            keys = [os.path.basename(combo.itemData(i)) for i in range(combo.count())]
            combo.setCurrentIndex(keys.index(select_key) if select_key in keys else 0)
        finally:
            combo.blockSignals(False)

    def _load_initial_project(self) -> None:
        ini_path = self._project_combo.currentData()
        if not ini_path:
            self._notify(f"프로젝트 ini 가 없습니다: {self._config_dir}", STATUS_WARNING)
            return

        initial_values = {}
        if self._settings.remember_last_values:
            initial_values = self._state.get_values(os.path.basename(ini_path))
        self._load_project(ini_path, initial_values)

        source = self._initial_source_path()
        if source:
            self._scene_bar.set_source_path(source, submit=True)

    def _initial_source_path(self) -> str:
        """DCC 연동 시 현재 씬 파일 경로를 구합니다. (standalone 에서는 빈 문자열)"""
        try:
            path = (self._get_file_dir() if self._get_file_dir else "") or ""
            name = (self._get_file_name() if self._get_file_name else "") or ""
        except Exception as e:
            print(f"[{APP_NAME}] 현재 씬 경로를 가져오지 못했습니다: {e}")
            return ""
        if name and os.path.basename(path) != name:
            path = os.path.join(path, name) if path else name
        return path

    def _on_project_changed(self, index: int) -> None:
        ini_path = self._project_combo.itemData(index)
        if ini_path:
            self._load_project(ini_path, self._scene_bar.applied_values, reset_explicit_defaults=True)

    def _load_project(self, ini_path: str, carry_values: dict, reset_explicit_defaults: bool = False) -> bool:
        """
        프로젝트를 로드하고 씬넘버를 확정합니다.

        Args:
            carry_values:            이어받을 값. 이 프로젝트에 같은 이름의 필드가 있으면 사용합니다.
            reset_explicit_defaults: True 면 ini 에 기본값이 명시된 필드((값), "값")는
                                     이어받지 않고 그 프로젝트의 기본값으로 초기화합니다. (프로젝트 전환 시)
        """
        self._note_widget.commit()  # 수정 중인 메모는 지금 프로젝트 ini 에 먼저 저장
        try:
            config = load_project_config(ini_path)
        except Exception as e:  # 파일 없음, ini 문법 오류 등
            self._notify(f"ini 로드 실패: {e}", STATUS_WARNING)
            return False

        self._config = config
        self._note_widget.set_note(config.note)
        self.setWindowTitle(f"{APP_NAME} - {config.title}")
        self._scene_bar.set_fields(config.fields)
        self._rebuild_path_groups()

        values = config.default_values()
        values.update({
            name: value for name, value in carry_values.items()
            if name in config.fields
            and not (reset_explicit_defaults and config.fields[name].explicit_default)
        })
        self._scene_bar.set_values(values, apply=True)

        self._notify(f"로드 완료: {config.key}")
        return True

    def _reload_current_project(self, current_key: Optional[str] = None) -> None:
        """
        ini 목록과 현재 프로젝트를 다시 읽습니다. 씬넘버는 유지합니다.
        current_key: 다시 선택할 프로젝트 파일명 (생략하면 지금 프로젝트, 없어졌으면 첫 프로젝트)
        """
        if current_key is None:
            current_key = os.path.basename(self._project_combo.currentData() or "")
        self._populate_project_combo(select_key=current_key)
        ini_path = self._project_combo.currentData()
        if ini_path:
            self._load_project(ini_path, carry_values=self._scene_bar.applied_values)

    def _effective_auto_copy(self) -> bool:
        """CREATE 시 자동 복사: 프로젝트 ini 설정 우선, 없으면 전역 설정."""
        if self._config is not None and self._config.auto_copy is not None:
            return self._config.auto_copy
        return self._settings.auto_copy

    def _rebuild_path_groups(self) -> None:
        for group in self._groups:
            self._path_layout.removeWidget(group)
            group.deleteLater()
        self._groups = []

        if self._config is None:
            return
        auto_copy = self._effective_auto_copy()
        for entry in self._config.paths:
            group = PathGroupWidget(entry, auto_copy=auto_copy, parent=self)
            group.status_message.connect(self._notify)
            group.folder_created.connect(lambda path: self._checker.check([path]))
            self._path_layout.insertWidget(self._path_layout.count() - 1, group)  # stretch 앞
            self._groups.append(group)

    # ──────────────────────────────────────────
    # 씬넘버 / 경로 갱신
    # ──────────────────────────────────────────

    def _on_source_submitted(self, source: str) -> None:
        if self._config is None:
            return
        extraction = extract_values(source, self._config)
        if not extraction:
            self._scene_bar.mark_source_invalid()
            self._notify(f"SOURCE 경로와 일치하는 rule 이 없습니다: {source}", STATUS_WARNING)
            return

        self._scene_bar.mark_source_used(source, flash=True)
        self._next_matched_rules = frozenset(extraction.matched_rules)
        self._scene_bar.set_values(extraction.values, apply=True)
        summary = ", ".join(f"{k}={v}" for k, v in extraction.values.items() if v != "")
        self._notify(f"SOURCE 에서 추출 [{' + '.join(extraction.matched_rules)}] {summary}", STATUS_SUCCESS)

    def _on_values_applied(self, values: dict) -> None:
        # 일치 rule 표시는 SOURCE 에서 추출해 확정한 경우에만 (필드 직접 SET 이면 해제)
        matched_rules, self._next_matched_rules = self._next_matched_rules, frozenset()

        paths = []
        for group in self._groups:
            paths += group.update_values(values, matched_rules)
        self._checker.check(paths)

        if self._config is None:
            return
        self._state.last_project = self._config.key
        self._state.set_values(self._config.key, values)
        self._state.save()

        if not self._restoring_history:
            self._history.push(HistoryEntry(
                project_path=self._config.source_path,
                source_text=self._scene_bar.source_text(),
                used_source=self._scene_bar.used_source,
                values=dict(values),
                matched_rules=matched_rules,
            ))
            self._update_history_actions()

    # ──────────────────────────────────────────
    # SET 이력 (뒤로 / 앞으로)
    # ──────────────────────────────────────────

    def go_home(self) -> None:
        """모든 씬넘버를 초기값(ini 기본값, 없으면 0)으로 SET 합니다. SOURCE 는 그대로 둡니다."""
        if self._config is None:
            return
        self._scene_bar.set_values(self._config.default_values(), apply=True)
        self._notify("씬넘버를 초기값으로 설정했습니다.")

    def go_back(self) -> None:
        self._restore_history_entry(self._history.back())

    def go_forward(self) -> None:
        self._restore_history_entry(self._history.forward())

    def _restore_history_entry(self, entry: Optional[HistoryEntry]) -> None:
        if entry is None:
            return
        with self._history_suppressed():
            if self._config is None or os.path.normcase(entry.project_path) != os.path.normcase(self._config.source_path):
                self._select_project_silently(entry.project_path)
                if not self._load_project(entry.project_path, carry_values=entry.values):
                    return
            self._scene_bar.set_source_path(entry.source_text)
            self._scene_bar.mark_source_used(entry.used_source)
            self._next_matched_rules = entry.matched_rules
            self._scene_bar.set_values(entry.values, apply=True)

    @contextlib.contextmanager
    def _history_suppressed(self):
        """이 안에서 일어나는 확정은 이력에 쌓지 않습니다."""
        previous, self._restoring_history = self._restoring_history, True
        try:
            yield
        finally:
            self._restoring_history = previous
            self._update_history_actions()

    def _select_project_silently(self, ini_path: str) -> None:
        combo = self._project_combo
        for index in range(combo.count()):
            if os.path.normcase(combo.itemData(index)) == os.path.normcase(ini_path):
                combo.blockSignals(True)
                combo.setCurrentIndex(index)
                combo.blockSignals(False)
                return

    def _update_history_actions(self) -> None:
        if self._back_action is not None:
            self._back_action.setEnabled(self._history.can_back)
        if self._forward_action is not None:
            self._forward_action.setEnabled(self._history.can_forward)

    def recheck_paths(self) -> None:
        """새로고침: 씬넘버는 그대로 두고 경로 존재 여부만 다시 확인합니다."""
        paths = []
        for group in self._groups:
            paths += group.mark_checking()
        self._checker.check(paths)
        self._notify("경로 존재 여부를 다시 확인합니다.")

    def _on_path_checked(self, path: str, exists: bool) -> None:
        for group in self._groups:
            group.apply_existence(path, exists)

    # ──────────────────────────────────────────
    # DCC 창 추적
    # ──────────────────────────────────────────

    def _setup_dcc_tracking(self) -> None:
        self._dcc_widget = DccTrackWidget()
        self._dcc_widget.lock_toggled.connect(self._on_dcc_lock_toggled)
        self._dcc_widget.apply_requested.connect(self._on_dcc_apply_requested)
        self._scene_bar.add_source_widget(self._dcc_widget)

        self._dcc_tracker = DccTracker(DEFAULT_DCC_REGISTRY_PATH, parent=self)
        self._dcc_tracker.scene_detected.connect(self._on_dcc_scene_detected)
        self._dcc_tracker.tracking_changed.connect(self._dcc_widget.set_tracking)
        self._apply_dcc_settings()

    def _apply_dcc_settings(self) -> None:
        if self._dcc_tracker is None:
            return
        settings = self._settings
        if settings.dcc_enabled:
            self._dcc_tracker.start()
            self._dcc_tracker.set_auto_refresh(settings.dcc_auto_refresh, settings.dcc_auto_refresh_interval)
        else:
            self._dcc_tracker.stop()
            self._set_pending_dcc_scene(None)
        self._dcc_widget.setVisible(settings.dcc_enabled)

    def _on_dcc_scene_detected(self, path: str, dcc_name: str) -> None:
        if self._dcc_widget.locked:
            self._set_pending_dcc_scene((path, dcc_name))
            return
        self._apply_dcc_scene(path, dcc_name)

    def _on_dcc_lock_toggled(self, locked: bool) -> None:
        if not locked and self._pending_dcc_scene:
            self._apply_dcc_scene(*self._pending_dcc_scene)

    def _on_dcc_apply_requested(self) -> None:
        """추적 표시 클릭: 락 / 이전 적용 여부와 관계없이 지금 DCC 씬을 적용합니다."""
        path = self._dcc_tracker.scene_path
        if path:
            self._apply_dcc_scene(path, self._dcc_tracker.dcc_name, force=True)

    def _set_pending_dcc_scene(self, scene: Optional[Tuple[str, str]]) -> None:
        self._pending_dcc_scene = scene
        if self._dcc_widget is not None:
            self._dcc_widget.set_pending(scene is not None)

    def _apply_dcc_scene(self, path: str, dcc_name: str, force: bool = False) -> None:
        """
        DCC 에서 읽은 씬 경로를 SOURCE 에 넣고 SET 합니다.
        현재 프로젝트 rule 과 맞지 않으면 Settings 의 mismatch 옵션을 따릅니다.
        """
        self._set_pending_dcc_scene(None)
        if self._config is None:
            return
        if not force and self._scene_bar.source_has_user_edits:
            self._notify(f"SOURCE 를 수정 중이라 {dcc_name} 씬을 적용하지 않았습니다: {path}", STATUS_WARNING)
            return

        if extract_values(path, self._config):
            self._scene_bar.set_source_path(path, submit=True)
            return

        mode = self._settings.dcc_mismatch
        if mode == DCC_MISMATCH_SWITCH:
            ini_path = self._find_project_for(path)
            if ini_path:
                with self._history_suppressed():  # 전환 중간 상태는 이력에 남기지 않음
                    self._select_project_silently(ini_path)
                    loaded = self._load_project(
                        ini_path, self._scene_bar.applied_values, reset_explicit_defaults=True
                    )
                if loaded:
                    self._scene_bar.set_source_path(path, submit=True)
                    return
        elif mode == DCC_MISMATCH_FILL:
            self._scene_bar.set_source_path(path)
            self._scene_bar.mark_source_invalid()
            self._notify(f"{dcc_name} 씬이 현재 프로젝트 rule 과 맞지 않습니다 (SOURCE 에만 입력): {path}",
                         STATUS_WARNING)
            return

        self._notify(f"{dcc_name} 씬이 현재 프로젝트 rule 과 맞지 않아 무시했습니다: {path}", STATUS_WARNING)

    def _find_project_for(self, path: str) -> Optional[str]:
        """현재 프로젝트를 제외한 ini 중 path 와 가장 많은 필드가 일치하는 프로젝트 ini 경로."""
        current = os.path.normcase(self._config.source_path) if self._config else ""
        best_path, best_count = None, 0
        for index in range(self._project_combo.count()):
            ini_path = self._project_combo.itemData(index)
            if os.path.normcase(ini_path) == current:
                continue
            try:
                extraction = extract_values(path, load_project_config(ini_path))
            except Exception as e:  # 깨진 ini 는 후보에서 제외
                print(f"[{APP_NAME}] {ini_path} 확인 실패: {e}")
                continue
            if extraction and len(extraction.values) > best_count:
                best_path, best_count = ini_path, len(extraction.values)
        return best_path

    # ──────────────────────────────────────────
    # 메뉴 슬롯
    # ──────────────────────────────────────────

    def _open_config_dir(self) -> None:
        try:
            open_in_file_browser(self._config_dir)
        except OSError as e:
            self._notify(f"열기 실패: {self._config_dir} ({e})", STATUS_WARNING)

    def _open_project_editor(self) -> None:
        """프로젝트 편집 창 (PROJECT 옆 버튼 / 메뉴)."""
        self.open_project_editor_for(self._config_dir)

    def open_project_editor_for(self, config_dir: str, parent: Optional[QtWidgets.QWidget] = None) -> None:
        """
        config_dir 의 프로젝트 편집 창. 지금 쓰는 폴더면 닫은 뒤 목록과 현재 프로젝트를 다시 읽습니다
        (이름 바꾼 프로젝트는 이어서 선택). Settings 에서 아직 적용 전인 다른 폴더면 편집만 합니다.
        """
        parent = parent or self
        if os.path.normcase(os.path.abspath(config_dir)) != os.path.normcase(os.path.abspath(self._config_dir)):
            dialog = ProjectEditorDialog(config_dir, parent=parent)
            exec_dialog(dialog)
            for old_key, new_key in dialog.renamed.items():
                self._state.rename_project(old_key, new_key)
            self._state.save()
            return

        self._note_widget.commit()  # 편집 창이 ini 를 다시 쓰기 전에 메모 저장
        current_key = os.path.basename(self._project_combo.currentData() or "")
        dialog = ProjectEditorDialog(self._config_dir, select_key=current_key, parent=parent)
        exec_dialog(dialog)
        for old_key, new_key in dialog.renamed.items():
            self._state.rename_project(old_key, new_key)
        self._state.save()
        with self._history_suppressed():
            self._reload_current_project(dialog.renamed.get(current_key, current_key))
        if self._project_combo.count() == 0:
            self._config = None
            self._note_widget.set_note("")
            self._rebuild_path_groups()
            self._notify(f"프로젝트 ini 가 없습니다: {self._config_dir}", STATUS_WARNING)

    def _on_note_height_changed(self, height: int) -> None:
        self._state.note_height = height
        self._state.save()

    def _save_project_note(self, note: str) -> None:
        """메모를 현재 프로젝트 ini 의 [SETTING] note 에 저장합니다. 실패하면 잠금을 다시 풀어 내용을 남깁니다."""
        if self._config is None:
            return
        path = self._config.source_path
        try:
            save_project_note(path, note)
        except (OSError, UnicodeDecodeError) as e:
            self._notify(f"메모 저장 실패: {e}", STATUS_WARNING)
            QtWidgets.QMessageBox.warning(
                self, "메모 저장 실패", f"{path}\n{e}\n\n저장하지 못한 메모:\n{note}",
            )
            self._note_widget.set_locked(False)
            return
        self._note_widget.mark_saved(note)
        self._notify(f"메모 저장: {os.path.basename(path)}", STATUS_SUCCESS)

    def _open_dcc_registry(self) -> None:
        """DCC 프로그램 목록 창. 저장하면 추적기가 다음 DCC 선택 때 새 목록을 읽습니다."""
        exec_dialog(DccRegistryDialog(DEFAULT_DCC_REGISTRY_PATH, parent=self))

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self._settings, parent=self, open_project_editor=self.open_project_editor_for)
        if not exec_dialog(dialog):
            return
        self._apply_dcc_settings()
        new_dir = self._settings.resolved_config_dir
        if os.path.normcase(new_dir) != os.path.normcase(self._config_dir):
            self._config_dir = new_dir
            self._populate_project_combo(select_key=self._state.last_project)
            ini_path = self._project_combo.currentData()
            if ini_path:
                self._load_project(ini_path, self._scene_bar.applied_values, reset_explicit_defaults=True)
        else:
            # 자동 복사 설정이 바뀌었을 수 있으므로 그룹만 다시 구성
            self._rebuild_path_groups()
            self._on_values_applied(self._scene_bar.applied_values)

    def _notify(self, message: str, level: str = STATUS_INFO) -> None:
        show_status(self.statusBar(), message, level)

    # ──────────────────────────────────────────
    # 업데이트 확인 / 설치
    # ──────────────────────────────────────────

    def _setup_update_action(self, action) -> None:
        action.setEnabled(True)
        action.setToolTip("GitHub 에 새 버전이 있는지 확인합니다.")
        action.triggered.connect(self.check_for_updates)
        self._update_actions.append(action)

    def check_for_updates(self) -> None:
        """GitHub 최신 릴리스를 백그라운드에서 확인합니다. 결과는 update_checked 로 받습니다."""
        if self._checking_update:
            return
        self._checking_update = True
        for action in self._update_actions:
            action.setEnabled(False)
        self._notify("업데이트 확인 중...", STATUS_INFO)
        threading.Thread(target=self._update_check_worker, name="UpdateCheck", daemon=True).start()

    def _update_check_worker(self) -> None:
        try:
            outcome: object = check_for_update(APP_VERSION)
        except UpdateCheckError as e:
            outcome = str(e)
        except Exception as e:  # 예상 못 한 오류도 UI 에 알림 (스레드에서 조용히 죽지 않도록)
            outcome = f"알 수 없는 오류: {e}"
        try:
            self.update_checked.emit(outcome)
        except RuntimeError:
            pass  # 창이 이미 닫힘

    def _on_update_checked(self, outcome: object) -> None:
        self._checking_update = False
        for action in self._update_actions:
            action.setEnabled(True)

        if not isinstance(outcome, UpdateCheckResult):
            self._notify(f"업데이트 확인 실패: {outcome}", STATUS_WARNING)
            QtWidgets.QMessageBox.warning(self, "업데이트 확인", f"최신 버전을 확인하지 못했습니다.\n\n{outcome}")
            return

        if not outcome.update_available:
            self._notify(f"최신 버전입니다 (ver.{APP_VERSION})", STATUS_SUCCESS)
            QtWidgets.QMessageBox.information(
                self, "업데이트 확인",
                f"최신 버전을 사용 중입니다.\n\n현재 버전: {APP_VERSION}\n최신 릴리스: {outcome.latest_version}",
            )
            return

        self._notify(f"새 버전이 있습니다: ver.{outcome.latest_version}", STATUS_INFO)
        blocker = install_blocker()
        if blocker is None and outcome.package is None:
            blocker = "릴리스에 배포 zip 이 없습니다."
        text = f"새 버전이 있습니다.\n\n현재 버전: {APP_VERSION}\n최신 버전: {outcome.latest_version}\n\n"
        if blocker is None:
            text += (
                "[업데이트 설치] 를 누르면 내려받아 검증한 뒤, 앱을 종료하고 이 폴더에 설치하고 다시 실행합니다.\n"
                "(config 폴더는 그대로 유지)"
            )
        else:
            text += f"자동 설치 불가: {blocker}\n\n릴리스 페이지에서 zip 을 받아 지금 폴더에 덮어 풀면 됩니다. (config 는 그대로 유지)"

        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Information)
        box.setWindowTitle("업데이트 확인")
        box.setText(text)
        if outcome.release_notes:
            box.setDetailedText(outcome.release_notes)
        install_btn = box.addButton("업데이트 설치", QtWidgets.QMessageBox.AcceptRole) if blocker is None else None
        open_btn = box.addButton("릴리스 페이지 열기", QtWidgets.QMessageBox.ActionRole)
        box.addButton("닫기", QtWidgets.QMessageBox.RejectRole)
        exec_dialog(box)
        clicked = box.clickedButton()
        if install_btn is not None and clicked is install_btn:
            self._start_update_install(outcome)
        elif clicked is open_btn:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(outcome.page_url))

    def _start_update_install(self, result: UpdateCheckResult) -> None:
        """다운로드 / 검증 / 압축 해제를 스레드에서 시작하고 진행 창을 띄웁니다."""
        for action in self._update_actions:
            action.setEnabled(False)
        self._update_cancel.clear()
        dialog = QtWidgets.QProgressDialog("업데이트 준비 중...", "취소", 0, 0, self)
        dialog.setWindowTitle(f"업데이트 ver.{result.latest_version}")
        dialog.setWindowModality(QtCore.Qt.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.setMinimumWidth(380)
        dialog.canceled.connect(self._update_cancel.set)
        dialog.show()
        self._update_progress_dialog = dialog
        threading.Thread(
            target=self._update_install_worker, args=(result,), name="UpdateInstall", daemon=True
        ).start()

    def _update_install_worker(self, result: UpdateCheckResult) -> None:
        try:
            outcome: object = prepare_update(result, self.update_progress.emit, self._update_cancel.is_set)
        except UpdateCancelled:
            outcome = None
        except UpdateInstallError as e:
            outcome = str(e)
        except Exception as e:
            outcome = f"알 수 없는 오류: {e}"
        try:
            self.update_prepared.emit(outcome)
        except RuntimeError:
            pass  # 창이 이미 닫힘

    def _on_update_progress(self, phase: str, done: int, total: int) -> None:
        dialog = self._update_progress_dialog
        if dialog is None or self._update_cancel.is_set():
            return
        if total <= 0:
            dialog.setRange(0, 0)  # 전체량을 모름: 움직이는 막대
            dialog.setLabelText(f"{phase}...")
            return
        dialog.setRange(0, 1000)
        dialog.setValue(int(done * 1000 / total))
        if phase == PHASE_DOWNLOAD:
            mega = 1024 * 1024
            dialog.setLabelText(f"{phase}... {done / mega:.1f} / {total / mega:.1f} MB")
        else:
            dialog.setLabelText(f"{phase}...")

    def _on_update_prepared(self, outcome: object) -> None:
        if self._update_progress_dialog is not None:
            self._update_progress_dialog.close()
            self._update_progress_dialog.deleteLater()
            self._update_progress_dialog = None
        for action in self._update_actions:
            action.setEnabled(True)

        if outcome is None:
            self._notify("업데이트를 취소했습니다.", STATUS_INFO)
            return
        if not isinstance(outcome, PreparedUpdate):
            self._notify("업데이트 실패", STATUS_WARNING)
            QtWidgets.QMessageBox.warning(self, "업데이트", f"업데이트를 설치하지 못했습니다.\n\n{outcome}")
            return
        try:
            launch_updater(outcome)
        except UpdateInstallError as e:
            QtWidgets.QMessageBox.warning(self, "업데이트", f"업데이트를 설치하지 못했습니다.\n\n{e}")
            return
        # 설치기는 이 프로세스가 끝나기를 기다렸다가 파일을 바꿉니다. 메모 / 상태는 closeEvent 에서 저장됩니다.
        self.close()
        QtWidgets.QApplication.quit()

    def _show_about(self) -> None:
        QtWidgets.QMessageBox.information(
            self, "버전 정보", f"{APP_NAME}\nver.{APP_VERSION}\n\n씬넘버로 관련 폴더 경로를 찾는 툴"
        )

    def apply_settings(self, settings: AppSettings) -> None:
        """외부(launcher 등)에서 settings 를 강제 적용할 때 사용합니다."""
        self._settings = settings
        self._config_dir = settings.resolved_config_dir
        self._populate_project_combo(select_key=self._state.last_project)
        self._load_initial_project()

    def closeEvent(self, event) -> None:
        self._note_widget.commit()
        if self._dcc_tracker is not None:
            self._dcc_tracker.stop()
        self._state.save()
        super().closeEvent(event)
