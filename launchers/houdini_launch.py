# ddl_scene_finder/launchers/houdini_launch.py
"""
Houdini 내부 진입점.

Houdini Python Shell 또는 shelf 버튼에 아래 코드를 붙여넣어 실행합니다:

import sys
_tool_root = "C:/tools/ddl_scene_finder"   # ← 실제 경로로 변경
_tool_root = "D:/Github/ddl_scene_finder/"   # ← 실제 경로로 변경
if _tool_root not in sys.path:
    sys.path.insert(0, _tool_root)

from launchers.houdini_launch import launch
launch()

패키지 자동 로드를 원한다면 Houdini 패키지 시스템을 활용하세요.
패키지 파일 예시 (houdini_package.json 참고):

    {
        "path": "C:/tools/ddl_scene_finder",
        "env": [
            { "PYTHONPATH": "C:/tools/ddl_scene_finder" }
        ]
    }
"""

from __future__ import annotations  # Python 3.9 이하에서 | 문법 허용

import sys
import os
from typing import Optional

_TOOL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TOOL_ROOT not in sys.path:
    sys.path.insert(0, _TOOL_ROOT)


def launch(config_dir: Optional[str] = None) -> None:
    """
    Houdini 내부에서 툴 윈도우를 띄웁니다.

    이미 열려 있는 윈도우가 있으면 앞으로 가져옵니다 (싱글톤 패턴).

    Args:
        config_dir: ini 파일 디렉토리 경로.
                    None이면 기본 config/projects/ 경로를 사용합니다.
    """
    try:
        import hou
    except ImportError:
        print("[houdini_launch] Houdini 환경이 아닙니다.")
        return

    global _WINDOW_INSTANCE  # noqa: PLW0603
    try:
        if _WINDOW_INSTANCE is not None and _WINDOW_INSTANCE.isVisible():
            _WINDOW_INSTANCE.raise_()
            _WINDOW_INSTANCE.activateWindow()
            return
    except RuntimeError:
        _WINDOW_INSTANCE = None

    # Houdini 메인 윈도우를 parent로 설정 → 창이 Houdini 위에 뜸
    houdini_main_window = hou.qt.mainWindow()

    from third_party.fxgui_bridge import apply_stylesheet, QT_BINDING
    from ui.main_window import MainWindow, _DEFAULT_CONFIG_DIR

    if QT_BINDING == "PySide6":
        from PySide6.QtWidgets import QApplication
    else:
        from PySide2.QtWidgets import QApplication

    app = QApplication.instance()
    if app:
        apply_stylesheet(app)

    _WINDOW_INSTANCE = MainWindow(
        config_dir=config_dir or _DEFAULT_CONFIG_DIR,
        parent=houdini_main_window,
    )

    # Houdini에서 툴 창은 Qt.Tool 플래그로 띄우는 것이 일반적
    # (메인 윈도우 위에 항상 떠있되, 최소화 시 함께 최소화됨)
    from third_party.fxgui_bridge import QT_BINDING
    if QT_BINDING == "PySide6":
        from PySide6.QtCore import Qt
    else:
        from PySide2.QtCore import Qt

    _WINDOW_INSTANCE.setWindowFlags(
        _WINDOW_INSTANCE.windowFlags() | Qt.Tool
    )
    _WINDOW_INSTANCE.show()


_WINDOW_INSTANCE = None
