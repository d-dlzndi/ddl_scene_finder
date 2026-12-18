# ddl_scene_finder/third_party/fxgui_bridge.py
"""
Qt 바인딩 / fxgui (https://github.com/healkeiser/fxgui) 의존성 브리지.

fxgui 가 있으면 FXMainWindow 와 fxgui 스타일을 사용하고,
없으면 순수 PySide6/PySide2 위젯과 최소 다크 스타일로 fallback 합니다.

ui 코드는 Qt 모듈도 항상 이 모듈에서 가져옵니다:
    from third_party.fxgui_bridge import QtWidgets, QtCore, QtGui, FXMainWindow, FXGUI_AVAILABLE

[fxgui FXMainWindow 커스터마이징 포인트]
    set_banner_text(text) / hide_banner() / show_banner()
    settings_action                        : Edit > Settings (기본 비활성)
    refresh_action                         : 툴바 새로고침 (Ctrl+Alt+R)
    main_menu / edit_menu / window_menu / help_menu
"""

import importlib


def _resolve_qt() -> str:
    for binding in ("PySide6", "PySide2"):
        try:
            importlib.import_module(binding)
            return binding
        except ImportError:
            continue
    raise ImportError("PySide2 또는 PySide6가 필요합니다.")


QT_BINDING = _resolve_qt()

if QT_BINDING == "PySide6":
    from PySide6 import QtCore, QtGui, QtWidgets
else:
    from PySide2 import QtCore, QtGui, QtWidgets

try:
    from fxgui import fxstyle, fxwidgets
    FXGUI_AVAILABLE = True
except ImportError:
    fxstyle = fxwidgets = None
    FXGUI_AVAILABLE = False

STATUS_INFO = "info"
STATUS_SUCCESS = "success"
STATUS_WARNING = "warning"

try:
    from fxgui.fxwidgets import _constants as _fx_constants
    _FX_SEVERITY = {
        STATUS_INFO: _fx_constants.INFO,
        STATUS_SUCCESS: _fx_constants.SUCCESS,
        STATUS_WARNING: _fx_constants.WARNING,
    }
except ImportError:
    _FX_SEVERITY = {}

FXMainWindow = getattr(fxwidgets, "FXMainWindow", QtWidgets.QMainWindow)


# 툴 고유 위젯 상태(property) 표시용 스타일. fxgui 스타일 위에 덧붙여도 안전한 범위만 정의합니다.
# 배경색은 반투명으로 지정해 어두운 / 밝은 테마 모두에서 글자가 읽히도록 합니다.
TOOL_STYLESHEET = """
    QPushButton[pending="true"] { border: 1px solid #d79b28; color: #f0b848; }

    QLineEdit[role="source"][state="used"]    { color: #7a7a7a; }
    QLineEdit[role="source"][state="invalid"] { border: 1px solid #c04848; }

    QSpinBox[fieldState="default"], QLineEdit[fieldState="default"] { color: #7a7a7a; }
    QSpinBox[fieldState="fixed"],   QLineEdit[fieldState="fixed"]   { color: #7a7a7a; font-style: italic; }
    QSpinBox[fieldState="modified"], QLineEdit[fieldState="modified"] {
        background-color: rgba(210, 60, 60, 0.45);
    }

    QLineEdit[role="path"][state="missing"]  { color: #7a7a7a; }
    QLineEdit[role="path"][state="checking"] { color: #7a7a7a; font-style: italic; }
    QLineEdit[role="path"][matched="true"]   { background-color: rgba(70, 180, 90, 0.35); }

    QToolButton[role="dccStatus"]                 { color: #9a9a9a; }
    QToolButton[role="dccStatus"][pending="true"] { color: #f0b848; }
"""

_FALLBACK_STYLESHEET = """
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
    QPushButton:hover    { background-color: #4a4d50; }
    QPushButton:pressed  { background-color: #2a2d30; }
    QPushButton:disabled { color: #555; background-color: #333; }

    QPushButton[role="create"]         { background-color: #8b1a1a; color: #ffffff; }
    QPushButton[role="create"]:hover   { background-color: #a52020; }
    QPushButton[role="create"]:disabled { color: #555; background-color: #333; }

    QGroupBox {
        border: 1px solid #444;
        border-radius: 4px;
        margin-top: 8px;
        padding-top: 4px;
        color: #aaaaaa;
        font-weight: bold;
    }
    QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
    QComboBox::drop-down { border: none; }
    QScrollArea { border: none; }
    QLineEdit[role="path"] { font-size: 11px; }
"""


def apply_stylesheet(target) -> None:
    """
    QApplication 또는 QWidget 에 기본 스타일을 적용합니다.
    fxgui 가 있으면 fxgui 에 저장된 테마, 없으면 최소 다크 스타일.

    TOOL_STYLESHEET 는 여기 포함하지 않습니다. fxgui 는 테마 전환 시 창 스타일시트를
    다시 쓰므로, MainWindow 가 중앙 위젯에 따로 적용합니다.
    """
    if FXGUI_AVAILABLE:
        try:
            target.setStyleSheet(fxstyle.load_stylesheet())
            return
        except Exception as e:
            print(f"[fxgui_bridge] fxgui 스타일 적용 실패, 기본 스타일 사용: {e}")
    target.setStyleSheet(_FALLBACK_STYLESHEET)


def show_status(status_bar: QtWidgets.QStatusBar, message: str,
                level: str = STATUS_INFO, duration: float = 5.0) -> None:
    """상태바 메시지. fxgui 상태바면 수준별 색/아이콘을 사용합니다."""
    severity = _FX_SEVERITY.get(level)
    if severity is not None:
        try:
            status_bar.showMessage(message, severity_type=severity, duration=duration)
            return
        except TypeError:  # fxgui 상태바가 아닌 경우
            pass
    status_bar.showMessage(message, int(duration * 1000))


def exec_dialog(dialog: QtWidgets.QDialog) -> int:
    """PySide6(exec) / PySide2(exec_) 호환 모달 실행."""
    run = getattr(dialog, "exec", None) or dialog.exec_
    return run()


def repolish(widget: QtWidgets.QWidget) -> None:
    """dynamic property 변경 후 스타일을 다시 적용합니다."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
