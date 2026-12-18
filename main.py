#!/usr/bin/env python
# ddl_scene_finder/main.py
"""
Standalone 진입점.

실행:
  python main.py
  python main.py --config-dir /path/to/your/ini/folder

Maya / Houdini 내부에서 사용 시:
  이 파일 대신 각 DCC용 launcher 파일을 만들고
  MainWindow(parent=<dcc_main_window>)를 호출하세요.
  (예정: launchers/maya_launch.py, launchers/houdini_launch.py)
"""

import sys
import os
import argparse

# 패키지 루트를 PYTHONPATH에 추가 (개발 시 편의용)
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from third_party.fxgui_bridge import QT_BINDING, apply_stylesheet

if QT_BINDING == "PySide6":
    from PySide6 import QtWidgets
else:
    from PySide2 import QtWidgets

from ui.main_window import MainWindow, _DEFAULT_CONFIG_DIR


def main():
    parser = argparse.ArgumentParser(description="fx_dcc_tool 저장 도우미")
    parser.add_argument(
        "--config-dir",
        default=_DEFAULT_CONFIG_DIR,
        help="프로젝트 ini 파일이 위치한 디렉토리 경로",
    )
    args = parser.parse_args()

    # QApplication이 이미 존재하면(DCC 내부) 재사용, 없으면 생성
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    window = MainWindow(config_dir=args.config_dir)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
