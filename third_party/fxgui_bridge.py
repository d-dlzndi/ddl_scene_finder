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
from typing import Callable, Optional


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
# "흐린 글자"(기본값 필드, 없는 폴더 경로)는 구분은 되되 잘 읽히도록 테마 밝기에 맞춘 색을 씁니다.
_DIM_TEXT_DARK_THEME = "#b4b4b4"
_DIM_TEXT_LIGHT_THEME = "#5a5a5a"
# 고정값(수정 불가) 필드 배경: 입력칸과 확실히 다르게 회색으로 막아 보이게
_LOCKED_FIELD_BG_DARK_THEME = "rgba(128, 128, 128, 0.30)"
_LOCKED_FIELD_BG_LIGHT_THEME = "rgba(128, 128, 128, 0.35)"

_TOOL_STYLESHEET_TEMPLATE = """
    QPushButton[pending="true"] { border: 1px solid #d79b28; color: #f0b848; }

    QSpinBox[fieldState="default"], QLineEdit[fieldState="default"] { color: %(dim)s; }
    QSpinBox[fieldState="fixed"],   QLineEdit[fieldState="fixed"]   {
        color: %(dim)s; font-style: italic;
        background-color: %(locked_bg)s; border: 1px dashed rgba(128, 128, 128, 0.70);
    }
    QSpinBox[fieldState="modified"], QLineEdit[fieldState="modified"] {
        background-color: rgba(210, 60, 60, 0.45);
    }

    QLineEdit[role="path"][state="missing"]  { color: %(dim)s; }
    QLineEdit[role="path"][state="checking"] { color: %(dim)s; font-style: italic; }
    QLineEdit[role="path"][matched="true"]   { background-color: rgba(70, 180, 90, 0.35); }

    QGroupBox#sceneBox { font-weight: bold; }

    QPlainTextEdit[role="projectNote"][locked="true"]  { background-color: rgba(128, 128, 128, 0.10); }
    QPlainTextEdit[role="projectNote"][locked="false"] { border: 1px solid #d79b28; }
    QToolButton[role="noteLock"] { font-size: 13px; padding: 0px 3px; }

    QPushButton[role="show"], QPushButton[role="create"], QPushButton[role="open"] {
        color: #ffffff; border-radius: 3px; padding: 2px 4px;
    }
    QPushButton[role="show"]          { background-color: rgba(45, 110, 210, 0.85); border: 1px solid #2d5fae; }
    QPushButton[role="show"]:hover    { background-color: rgba(70, 135, 235, 0.95); }
    QPushButton[role="show"]:pressed  { background-color: rgba(35, 85, 170, 0.95); }
    QPushButton[role="create"]         { background-color: rgba(200, 55, 55, 0.85); border: 1px solid #9c3030; }
    QPushButton[role="create"]:hover   { background-color: rgba(225, 75, 75, 0.95); }
    QPushButton[role="create"]:pressed { background-color: rgba(165, 40, 40, 0.95); }
    QPushButton[role="open"]           { background-color: rgba(225, 175, 35, 0.92); border: 1px solid #a67c12; color: #1e1e1e; }
    QPushButton[role="open"]:hover     { background-color: rgba(245, 198, 60, 0.97); }
    QPushButton[role="open"]:pressed   { background-color: rgba(190, 145, 20, 0.97); }
    QPushButton[role="show"]:disabled, QPushButton[role="create"]:disabled, QPushButton[role="open"]:disabled {
        background-color: rgba(128, 128, 128, 0.18); border: 1px solid rgba(128, 128, 128, 0.35);
        color: %(dim)s;
    }
"""


def is_light_theme() -> bool:
    """현재 fxgui 테마가 밝은 테마인지. fxgui 가 없으면 (최소 다크 스타일) False."""
    if not FXGUI_AVAILABLE:
        return False
    try:
        return bool(fxstyle.is_light_theme())
    except Exception:
        return False


def tool_stylesheet(light_theme: Optional[bool] = None) -> str:
    """중앙 위젯용 툴 스타일. light_theme 을 생략하면 현재 테마로 판단합니다."""
    if light_theme is None:
        light_theme = is_light_theme()
    dim = _DIM_TEXT_LIGHT_THEME if light_theme else _DIM_TEXT_DARK_THEME
    locked_bg = _LOCKED_FIELD_BG_LIGHT_THEME if light_theme else _LOCKED_FIELD_BG_DARK_THEME
    return _TOOL_STYLESHEET_TEMPLATE % {"dim": dim, "locked_bg": locked_bg}


def connect_theme_changed(callback: Callable[..., None]) -> None:
    """fxgui 테마가 바뀔 때 callback 호출 (fxgui 가 없으면 아무것도 하지 않음)."""
    manager = getattr(fxstyle, "theme_manager", None) if FXGUI_AVAILABLE else None
    signal = getattr(manager, "theme_changed", None)
    if signal is not None:
        signal.connect(callback)

# SOURCE 줄: 테마와 관계없이 항상 어두운 띠. 띠 위젯에 직접 적용하므로 앱 / 창 스타일보다 우선합니다.
SOURCE_STRIP_STYLESHEET = """
    #sourceStrip { background-color: #1b1d20; border: none; border-bottom: 1px solid #0c0d0f; }
    #sourceStrip QWidget { background: transparent; color: #d6d6d6; }
    #sourceStrip QLabel  { color: #d6d6d6; font-weight: bold; }
    #sourceStrip QLineEdit {
        background-color: #101113; color: #e8e8e8;
        border: 1px solid #3a3e44; border-radius: 3px; padding: 3px 6px;
        selection-background-color: #3d6fb4; selection-color: #ffffff;
    }
    #sourceStrip QLineEdit:focus { border: 1px solid #5a8fd8; }
    #sourceStrip QLineEdit[state="used"]    { color: #8a8a8a; }
    #sourceStrip QLineEdit[state="success"] { color: #ffffff; background-color: #2f6b3a; border: 1px solid #4fa060; }
    #sourceStrip QLineEdit[state="invalid"] { border: 1px solid #d05050; }
    #sourceStrip QToolButton {
        color: #b4b4b4; background: transparent; border: 1px solid transparent;
        border-radius: 3px; padding: 2px 5px;
    }
    #sourceStrip QToolButton:hover    { background-color: #2b2e33; }
    #sourceStrip QToolButton:checked  { background-color: #3a3d42; border: 1px solid #55595f; }
    #sourceStrip QToolButton:disabled { color: #6a6a6a; }
    #sourceStrip QToolButton[pending="true"] { color: #f0b848; }
    #sourceStrip QToolButton[role="dccLock"] { font-size: 14px; padding: 0px 3px; }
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

    QPushButton[role="open"]           { background-color: #b88a14; color: #1e1e1e; }
    QPushButton[role="open"]:hover     { background-color: #d4a020; }
    QPushButton[role="open"]:disabled  { color: #555; background-color: #333; }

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

    tool_stylesheet() 는 여기 포함하지 않습니다. fxgui 는 테마 전환 시 창 스타일시트를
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


def set_theme_icon(button: QtWidgets.QAbstractButton, icon_name: str, fallback_text: str) -> None:
    """
    fxgui material 아이콘(기본 round 스타일)을 테마 색으로 버튼에 붙입니다. 테마가 바뀌면 fxgui 가 색을 갱신합니다.
    fxgui 가 없거나 아이콘을 못 읽으면 fallback_text 를 글자로 표시합니다.
    (✎ 같은 기호 글자는 폰트에 따라 검은 이모지로 그려져 테마와 어울리지 않음)
    """
    if FXGUI_AVAILABLE:
        try:
            from fxgui import fxicons
            if not fxicons.set_icon(button, icon_name).isNull():
                button.setText("")
                return
        except Exception as e:
            print(f"[fxgui_bridge] 아이콘 '{icon_name}' 적용 실패: {e}")
    button.setText(fallback_text)


def repolish(widget: QtWidgets.QWidget) -> None:
    """dynamic property 변경 후 스타일을 다시 적용합니다."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
