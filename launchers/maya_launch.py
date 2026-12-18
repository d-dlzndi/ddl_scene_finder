"""
Maya 내부 진입점.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Shelf / Script Editor 사용법 (최초 1회)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    import sys
    _root = "C:/tools/fx_particle_tool"   # ← 실제 경로로 변경
    if _root not in sys.path:
        sys.path.insert(0, _root)
 
    from launchers.maya_launch import launch
    launch()
 
두 번째 실행부터는 launch() 한 줄만 호출해도 됩니다.
launchers/maya_launch.py 자체를 수정했을 때만 Maya를 재시작하거나
아래 force_reload=True 인자를 사용하세요.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
개발 중 코드 수정 반영 방법
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    launch(force_reload=True)   # 창을 닫고 모든 모듈을 reload한 뒤 새 창을 엽니다.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
reload 순서가 중요한 이유
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Python의 importlib.reload()는 모듈의 코드를 다시 실행하지만,
이미 다른 모듈에서 'from X import Y'로 바인딩된 이름은 갱신하지 않습니다.
따라서 의존성 그래프의 리프(하위) 모듈부터 루트(상위) 모듈 순으로
reload해야 상위 모듈이 reload될 때 최신 하위 클래스를 다시 import합니다.
 
현재 의존성 순서 (하위 → 상위):
    core.ini_parser
    core.path_resolver
    core.path_extractor       (optional, import되어 있을 때만)
    third_party.fxgui_bridge
    ui.settings_dialog
    ui.scene_number_bar
    ui.path_group_widget
    ui.main_window            ← 최상위, 가장 마지막에 reload
"""
 
from __future__ import annotations
 
import sys
import os
import importlib
from typing import Optional
 
_TOOL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TOOL_ROOT not in sys.path:
    sys.path.insert(0, _TOOL_ROOT)
 
# ──────────────────────────────────────────────
# reload 대상 모듈 목록 (의존성 하위 → 상위 순)
# ──────────────────────────────────────────────
# 이 목록에 새 모듈을 추가할 때는 반드시 의존 순서를 지켜주세요.
# 목록에 없는 모듈(예: core.mel_caller)은 reload되지 않습니다.
# 필요하면 해당 이름을 목록에 추가하세요.
 
_RELOAD_ORDER = [
    "core.ini_parser",
    "core.path_resolver",
    "core.path_extractor",
    "core.mel_caller",
    "core.houdini_utils",
    "third_party.fxgui_bridge",
    "ui.settings_dialog",
    "ui.scene_number_bar",
    "ui.path_group_widget",
    "ui.main_window",
]
 
 
def _reload_modules() -> None:
    """
    _RELOAD_ORDER에 정의된 순서로 모듈을 reload합니다.
    sys.modules에 없는 항목은 조용히 건너뜁니다.
    """
    reloaded = []
    skipped = []
    for mod_name in _RELOAD_ORDER:
        if mod_name in sys.modules:
            try:
                importlib.reload(sys.modules[mod_name])
                reloaded.append(mod_name)
            except Exception as e:
                print(f"[maya_launch] reload 실패 — {mod_name}: {e}")
        else:
            skipped.append(mod_name)
 
    print(f"[maya_launch] reload 완료 ({len(reloaded)}개): {', '.join(reloaded)}")
    if skipped:
        print(f"[maya_launch] 건너뜀  ({len(skipped)}개): {', '.join(skipped)}")
 
 
def _get_maya_main_window():
    """Maya 메인 윈도우의 QWidget 포인터를 반환합니다."""
    try:
        import maya.OpenMayaUI as omui
    except ImportError:
        print("[maya_launch] Maya 환경이 아닙니다.")
        return None
 
    try:
        from shiboken2 import wrapInstance
        from PySide2.QtWidgets import QWidget
    except ImportError:
        try:
            from shiboken6 import wrapInstance
            from PySide6.QtWidgets import QWidget
        except ImportError:
            print("[maya_launch] shiboken2 또는 shiboken6가 필요합니다.")
            return None
 
    ptr = int(omui.MQtUtil.mainWindow())
    return wrapInstance(ptr, QWidget)
 
 
 
 
# ──────────────────────────────────────────────
# 임포트용 메소드
# ──────────────────────────────────────────────


def get_scene_path() -> str:
    from core.mel_caller import MelCaller, require_maya
    caller = MelCaller()
    return caller.get_scene_path()


def get_scene_name() -> str:
    from core.mel_caller import MelCaller, require_maya
    caller = MelCaller()
    return caller.get_scene_name()

 
# ──────────────────────────────────────────────
# 싱글톤 인스턴스
# ──────────────────────────────────────────────
 
_WINDOW_INSTANCE = None

def launch(
    config_dir: Optional[str] = None,
    force_reload: bool = False,
) -> None:
    """
    Maya 내부에서 툴 윈도우를 띄웁니다.
 
    Args:
        config_dir:    ini 파일 디렉토리 경로.
                       None이면 기본 config/projects/ 경로를 사용합니다.
        force_reload:  True이면 기존 창을 닫고 모든 모듈을 reload한 뒤
                       새 창을 엽니다. 개발 중 코드 수정 반영에 사용합니다.
    """
    global _WINDOW_INSTANCE
 
    maya_main = _get_maya_main_window()
    if maya_main is None:
        return
 
    # ── 기존 창 처리 ──────────────────────────
    window_alive = False
    try:
        if _WINDOW_INSTANCE is not None and _WINDOW_INSTANCE.isVisible():
            window_alive = True
    except RuntimeError:
        # C++ 객체가 이미 삭제된 경우
        _WINDOW_INSTANCE = None
 
    if window_alive and not force_reload:
        # 일반 실행: 창이 살아있으면 앞으로 가져오기만 합니다.
        _WINDOW_INSTANCE.raise_()
        _WINDOW_INSTANCE.activateWindow()
        return
 
    if window_alive and force_reload:
        # force_reload: 창을 먼저 닫습니다.
        # close()를 호출하면 closeEvent가 발생해 창이 숨겨지거나 파괴됩니다.
        _WINDOW_INSTANCE.close()
        _WINDOW_INSTANCE.deleteLater()
        _WINDOW_INSTANCE = None
 
    # ── 모듈 reload ───────────────────────────
    # force_reload이거나 최초 실행(아직 import되지 않은 경우)에도
    # 모듈이 sys.modules에 있으면 reload합니다.
    # 최초 실행 시에는 sys.modules에 없으므로 _reload_modules()가
    # 조용히 건너뛰고, 아래 import 문에서 최초 로딩됩니다.
    if force_reload:
        _reload_modules()
 
    # ── 최신 모듈에서 클래스 참조 ─────────────
    # reload 후에는 sys.modules에서 직접 가져와야 최신 클래스를 참조합니다.
    # 'from ui.main_window import MainWindow' 처럼 직접 쓰면
    # reload 이전에 바인딩된 구 클래스를 참조할 수 있습니다.
    from ui.main_window import _DEFAULT_CONFIG_DIR
    MainWindow = sys.modules["ui.main_window"].MainWindow \
        if "ui.main_window" in sys.modules \
        else __import__("ui.main_window", fromlist=["MainWindow"]).MainWindow
 
    from third_party.fxgui_bridge import apply_stylesheet, QT_BINDING
    if QT_BINDING == "PySide6":
        from PySide6.QtWidgets import QApplication
    else:
        from PySide2.QtWidgets import QApplication

    _WINDOW_INSTANCE = MainWindow(
        get_file_dir= get_scene_path,
        get_file_name= get_scene_name,
        config_dir=config_dir or _DEFAULT_CONFIG_DIR,
        parent=maya_main,
    )
    _WINDOW_INSTANCE.show()
    
    apply_stylesheet(_WINDOW_INSTANCE)
    
    print(f"[maya_launch] 창 {'재'if force_reload else ''}생성 완료")