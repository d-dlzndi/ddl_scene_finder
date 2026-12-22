# ddl_scene_finder/dev_reload.py
"""
개발용 라이브 리로드 진입점.

ui/ 디렉토리 하위 .py 파일이 저장될 때마다 MainWindow를 재생성합니다.
core/ 변경은 importlib.reload()로 반영합니다.

실행:
    python dev_reload.py

요구사항:
    pip install watchdog

─────────────────────────────────────────────────
동작 원리
─────────────────────────────────────────────────
Qt 위젯은 C++ 객체와 묶여 있어서 모듈을 reload()해도
이미 인스턴스화된 객체는 교체되지 않습니다.
그래서 "창 닫기 → 관련 모듈 reload → 창 다시 열기" 패턴을 씁니다.

watchdog이 파일 변경을 감지하면 Qt 메인 스레드로
QTimer.singleShot(0, ...) 을 통해 안전하게 리로드 함수를 실행합니다.
(watchdog 콜백은 별도 스레드에서 실행되므로 직접 Qt 호출은 금지)

─────────────────────────────────────────────────
한계
─────────────────────────────────────────────────
- 클래스 정의 자체가 바뀌는 수준(새 __init__ 인자 추가 등)은
  자동 반영이 어렵습니다. 그 경우 dev_reload.py 자체를 재시작하세요.
- Maya/Houdini 내부 개발 시에는 이 스크립트 대신 DCC 내부의
  Script Editor에서 직접 reload()를 호출하는 것이 더 안정적입니다.
"""

import sys
import os
import importlib
import traceback

# 패키지 루트 설정
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from third_party.fxgui_bridge import QtCore, QtWidgets, apply_stylesheet


# ──────────────────────────────────────────────
# 감시 대상 모듈 목록
# reload 순서가 중요합니다: 의존성 하위 → 상위 순으로 나열합니다.
# ──────────────────────────────────────────────

# (모듈 임포트 경로, 파일 경로) 쌍
_WATCHED_MODULES = [
    # core 먼저
    ("core.project_note",         os.path.join(_ROOT, "core", "project_note.py")),
    ("core.ini_parser",           os.path.join(_ROOT, "core", "ini_parser.py")),
    ("core.path_resolver",        os.path.join(_ROOT, "core", "path_resolver.py")),
    ("core.path_extractor",       os.path.join(_ROOT, "core", "path_extractor.py")),
    ("core.project_document",     os.path.join(_ROOT, "core", "project_document.py")),
    ("core.app_settings",         os.path.join(_ROOT, "core", "app_settings.py")),
    ("core.dcc_registry",         os.path.join(_ROOT, "core", "dcc_registry.py")),
    ("core.window_probe",         os.path.join(_ROOT, "core", "window_probe.py")),
    ("core.update_checker",       os.path.join(_ROOT, "core", "update_checker.py")),
    ("core.update_installer",     os.path.join(_ROOT, "core", "update_installer.py")),
    # third_party
    ("third_party.fxgui_bridge",  os.path.join(_ROOT, "third_party", "fxgui_bridge.py")),
    # ui (의존성 순서)
    ("ui.path_checker",           os.path.join(_ROOT, "ui", "path_checker.py")),
    ("ui.dcc_tracker",            os.path.join(_ROOT, "ui", "dcc_tracker.py")),
    ("ui.dcc_registry_dialog",    os.path.join(_ROOT, "ui", "dcc_registry_dialog.py")),
    ("ui.scene_number_bar",       os.path.join(_ROOT, "ui", "scene_number_bar.py")),
    ("ui.path_group_widget",      os.path.join(_ROOT, "ui", "path_group_widget.py")),
    ("ui.project_editor_dialog",  os.path.join(_ROOT, "ui", "project_editor_dialog.py")),
    ("ui.project_note_widget",    os.path.join(_ROOT, "ui", "project_note_widget.py")),
    ("ui.settings_dialog",        os.path.join(_ROOT, "ui", "settings_dialog.py")),
    ("ui.main_window",            os.path.join(_ROOT, "ui", "main_window.py")),
]

# 감시할 디렉토리 (ui/ + core/)
_WATCH_DIRS = [
    os.path.join(_ROOT, "ui"),
    os.path.join(_ROOT, "core"),
    os.path.join(_ROOT, "third_party"),
]


# ──────────────────────────────────────────────
# 리로드 컨트롤러
# ──────────────────────────────────────────────

class ReloadController(QtCore.QObject):
    """
    watchdog 콜백 → Qt 메인 스레드 리로드를 중계합니다.
    """
    reload_requested = QtCore.Signal(str)  # 변경된 파일 경로

    def __init__(self, window_factory, parent=None):
        """
        Args:
            window_factory: () -> QWidget  메인 윈도우 생성 함수
        """
        super().__init__(parent)
        self._factory = window_factory
        self._window = None
        self.reload_requested.connect(self._do_reload)

    def create_initial_window(self):
        self._window = self._factory()
        self._window.show()

    def request_reload(self, changed_path: str):
        """watchdog 스레드에서 호출 → Qt 스레드로 시그널 전달."""
        self.reload_requested.emit(changed_path)

    def _do_reload(self, changed_path: str):
        """Qt 메인 스레드에서 실행됩니다."""
        rel = os.path.relpath(changed_path, _ROOT)
        print(f"\n[dev_reload] 변경 감지: {rel}")

        # 현재 창 닫기
        if self._window is not None:
            try:
                # 창 geometry 저장 (재생성 시 복원)
                self._geometry = self._window.saveGeometry()
                self._window.close()
                self._window.deleteLater()
                self._window = None
            except RuntimeError:
                pass

        # 관련 모듈 reload
        for mod_name, _ in _WATCHED_MODULES:
            if mod_name in sys.modules:
                try:
                    importlib.reload(sys.modules[mod_name])
                    print(f"  reload: {mod_name}")
                except Exception:
                    print(f"  reload 실패: {mod_name}")
                    traceback.print_exc()

        # 새 창 생성
        try:
            self._window = self._factory()
            if hasattr(self, "_geometry"):
                self._window.restoreGeometry(self._geometry)
            self._window.show()
            print("[dev_reload] 재생성 완료\n")
        except Exception:
            print("[dev_reload] 창 재생성 실패:")
            traceback.print_exc()


# ──────────────────────────────────────────────
# watchdog 파일 감시자
# ──────────────────────────────────────────────

def _setup_watchdog(controller: ReloadController):
    """
    watchdog FileSystemEventHandler를 설정하고 Observer를 시작합니다.
    .py 파일 변경(수정) 이벤트만 처리합니다.
    """
    try:
        from watchdog.observers import Observer
        from watchdog.events import FileSystemEventHandler
    except ImportError:
        print("[dev_reload] watchdog가 설치되어 있지 않습니다.")
        print("  pip install watchdog")
        return None

    class _Handler(FileSystemEventHandler):
        def __init__(self, ctrl: ReloadController):
            self._ctrl = ctrl
            self._last_path = ""  # 연속 이벤트 중복 방지

        def on_modified(self, event):
            if event.is_directory:
                return
            if not event.src_path.endswith(".py"):
                return
            # 에디터에 따라 수정 이벤트가 2회 연속 발생하는 경우 방지
            if event.src_path == self._last_path:
                return
            self._last_path = event.src_path
            self._ctrl.request_reload(event.src_path)

    observer = Observer()
    handler = _Handler(controller)
    for watch_dir in _WATCH_DIRS:
        observer.schedule(handler, watch_dir, recursive=False)

    observer.start()
    print("[dev_reload] 파일 감시 시작:")
    for d in _WATCH_DIRS:
        print(f"  {os.path.relpath(d, _ROOT)}/")
    return observer


# ──────────────────────────────────────────────
# 진입점
# ──────────────────────────────────────────────

def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    apply_stylesheet(app)

    # 모듈을 미리 모두 import해 두어야 reload 대상으로 등록됩니다.
    import ui.main_window  # noqa: F401

    def window_factory():
        # reload 후 최신 클래스를 다시 참조합니다.
        return importlib.import_module("ui.main_window").MainWindow()

    controller = ReloadController(window_factory)
    controller.create_initial_window()

    observer = _setup_watchdog(controller)

    def on_quit():
        if observer is not None:
            observer.stop()
            observer.join()

    app.aboutToQuit.connect(on_quit)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
