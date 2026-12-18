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

from third_party.fxgui_bridge import QtWidgets, apply_stylesheet  # noqa: E402
from ui.main_window import APP_NAME, MainWindow  # noqa: E402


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

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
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
