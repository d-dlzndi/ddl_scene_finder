# ddl_scene_finder/third_party/fxgui_bridge.py
"""
fxgui (https://github.com/healkeiser/fxgui) 의존성 브리지.

fxgui가 PYTHONPATH에 있으면 해당 위젯을 사용하고,
없으면 순수 PySide2/PySide6 위젯으로 fallback합니다.
이렇게 하면 standalone/Maya/Houdini 모두 동일한 ui 코드로 동작합니다.

사용 측에서는 항상 이 모듈에서 import하세요:
  from third_party.fxgui_bridge import (
      FXMainWindow, FXGUI_AVAILABLE, apply_stylesheet
  )

[fxgui FXMainWindow 커스터마이징 가이드]
  fxgui가 있을 때 FXMainWindow는 다음 퍼블릭 API를 제공합니다:
    - hide_banner() / show_banner()       : 배너 숨기기/보이기
    - set_banner_text(text)               : 배너 텍스트 변경
    - set_banner_icon(icon_name, size)    : 배너 아이콘 변경
    - settings_action                     : Edit > Settings 액션 (기본 비활성)
    - main_menu / edit_menu / window_menu / help_menu : 기존 메뉴 참조

  MainWindow.__init__에서 super().__init__() 호출 후
  이 메서드들을 사용해 커스터마이징하세요. (main_window.py 참고)
"""

import importlib

# ──────────────────────────────────────────────
# Qt 바인딩 감지 (Maya=PySide2, Houdini/standalone=PySide6 or PySide2)
# ──────────────────────────────────────────────

def _resolve_qt():
    """사용 가능한 Qt 바인딩을 반환합니다."""
    for binding in ("PySide6", "PySide2"):
        try:
            importlib.import_module(binding)
            return binding
        except ImportError:
            continue
    raise ImportError("PySide2 또는 PySide6가 필요합니다.")

QT_BINDING = _resolve_qt()

if QT_BINDING == "PySide6":
    from PySide6 import QtWidgets, QtCore, QtGui
else:
    from PySide2 import QtWidgets, QtCore, QtGui


# ──────────────────────────────────────────────
# fxgui 가용 여부 확인
# ──────────────────────────────────────────────

try:
    import fxgui
    from fxgui import fxwidgets, fxstyle
    FXGUI_AVAILABLE = True
except ImportError:
    FXGUI_AVAILABLE = False


# ──────────────────────────────────────────────
# 브리지 위젯 정의
# ──────────────────────────────────────────────

if FXGUI_AVAILABLE:
    try:
        FXMainWindow = fxwidgets.FXMainWindow
    except AttributeError:
        FXMainWindow = QtWidgets.QMainWindow

    def apply_stylesheet(app: QtWidgets.QApplication):
        """fxgui 다크 테마를 애플리케이션에 적용합니다."""
        try:
            fxstyle.load_stylesheet(app)
        except Exception:
            pass

else:
    FXMainWindow = QtWidgets.QMainWindow

    def apply_stylesheet(app: QtWidgets.QApplication):
        """
        fxgui 없을 때 사용하는 최소 다크 스타일시트.
        VFX 툴 표준 배경색(#2b2b2b)에 맞춥니다.
        """
        app.setStyleSheet("""
            QWidget {
                background-color: #2b2b2b;
                color: #cccccc;
                font-family: "Segoe UI", Arial, sans-serif;
                font-size: 12px;
            }
            QLineEdit, QSpinBox, QComboBox {
                background-color: #1e1e1e;
                border: 1px solid #444;
                border-radius: 2px;
                padding: 2px 4px;
                color: #dddddd;
            }
            QPushButton {
                background-color: #3c3f41;
                border: 1px solid #555;
                border-radius: 3px;
                padding: 3px 8px;
                color: #cccccc;
            }
            QPushButton:hover   { background-color: #4a4d50; }
            QPushButton:pressed { background-color: #2a2d30; }
            QPushButton:disabled { color: #555; background-color: #333; }

            /* CREATE 버튼 – 강조색 */
            QPushButton[role="create"] {
                background-color: #8b1a1a;
                color: #ffffff;
            }
            QPushButton[role="create"]:hover { background-color: #a52020; }

            QGroupBox {
                border: 1px solid #444;
                border-radius: 4px;
                margin-top: 8px;
                padding-top: 4px;
                color: #aaaaaa;
                font-weight: bold;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 8px;
                padding: 0 4px;
            }
            QComboBox::drop-down { border: none; }
            QScrollArea { border: none; }
            QLabel[role="path"] {
                color: #888888;
                font-size: 11px;
            }
        """)
