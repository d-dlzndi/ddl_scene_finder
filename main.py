#!/usr/bin/env python
# ddl_scene_finder/main.py
"""
Standalone 진입점.

실행:
  python main.py
  python main.py --config-dir /path/to/your/ini/folder
  python main.py --source "Y:/01_scenes/season01/ep105/sc010/0020/scene.hip"

Maya / Houdini 내부 실행은 launchers/ 를 사용하세요.
"""

import argparse
import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from core.app_settings import APP_ICON_PATH, ensure_config_root  # noqa: E402
from third_party.fxgui_bridge import QtGui, QtWidgets, apply_stylesheet  # noqa: E402
from ui.main_window import APP_NAME, MainWindow  # noqa: E402


def _set_windows_app_id() -> None:
    """
    python.exe 로 실행해도 작업 표시줄에 파이썬 아이콘 대신 앱 아이콘이 보이도록
    별도의 AppUserModelID 를 지정합니다. (Windows 전용, 실패해도 무시)
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)
    except (AttributeError, OSError):
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} - 씬넘버로 관련 폴더 경로 찾기")
    parser.add_argument(
        "--config-dir",
        default=None,
        help="프로젝트 ini 파일 디렉토리 (기본: Settings 에 지정된 경로)",
    )
    parser.add_argument(
        "--source",
        default=None,
        help="시작 시 SOURCE 칸에 넣고 씬넘버를 추출할 씬 파일 / 폴더 경로",
    )
    args = parser.parse_args()

    # 첫 실행 (또는 config 일부가 없을 때): 예시 config 에서 없는 것만 채움. 기존 파일은 덮어쓰지 않음.
    for path in ensure_config_root():
        print(f"[{APP_NAME}] 예시 config 생성: {path}")

    _set_windows_app_id()
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    if APP_ICON_PATH:
        app.setWindowIcon(QtGui.QIcon(APP_ICON_PATH))
    apply_stylesheet(app)

    source = args.source
    window = MainWindow(
        get_file_dir=(lambda: source) if source else None,
        config_dir=args.config_dir,
        track_dcc_windows=True,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
