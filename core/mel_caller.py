# ddl_scene_finder/core/mel_caller.py
"""
Maya MEL 및 Python API 호출 래퍼.

Maya 환경 밖에서 import 해도 안전하게 설계되어 있습니다.
(임포트 시점에 maya 모듈을 직접 참조하지 않음)

사용 패턴:
    from core.mel_caller import MelCaller, require_maya

    caller = MelCaller()

    # MEL 실행
    caller.eval('print "hello"')

    # 현재 씬 경로 가져오기
    scene_path = caller.get_scene_path()

    # 씬 저장 (주어진 경로로)
    caller.save_scene("/path/to/scene.ma")
"""

from __future__ import annotations

import os
import functools
from typing import Any, Optional


# ──────────────────────────────────────────────
# 환경 감지
# ──────────────────────────────────────────────

def is_maya() -> bool:
    """현재 실행 컨텍스트가 Maya 인지 확인합니다."""
    try:
        import maya.cmds  # noqa: F401
        return True
    except ImportError:
        return False


def require_maya(func):
    """
    Maya 환경에서만 실행되어야 하는 메서드에 붙이는 데코레이터.
    Maya 밖에서 호출하면 RuntimeError 대신 None을 반환하고 경고를 출력합니다.
    필요에 따라 raise 로 변경해도 됩니다.
    """
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        if not is_maya():
            print(f"[MelCaller] Warning: '{func.__name__}' 는 Maya 환경에서만 동작합니다.")
            return None
        return func(*args, **kwargs)
    return wrapper


# ──────────────────────────────────────────────
# 메인 클래스
# ──────────────────────────────────────────────

class MelCaller:
    """
    Maya MEL / cmds / OpenMaya API 를 래핑하는 유틸리티 클래스.

    DCC 간 인터페이스를 통일하기 위해 core 레이어에 위치합니다.
    ui 레이어는 이 클래스만 의존합니다.
    """

    # ── MEL ────────────────────────────────────

    @require_maya
    def eval(self, mel_command: str) -> Any:
        """
        MEL 명령어 문자열을 실행합니다.

        Args:
            mel_command: 실행할 MEL 명령어 (예: 'print "hello\\n"')

        Returns:
            MEL 반환값 (타입은 명령어에 따라 다름)

        Examples:
            caller.eval('file -f -new')
            result = caller.eval('getenv "HOME"')
        """
        import maya.mel as mel
        return mel.eval(mel_command)

    @require_maya
    def cmd(self, *args, **kwargs) -> Any:
        """
        maya.cmds 함수를 직접 호출합니다.
        mel_caller.cmd('polySphere', radius=1) 형태로 사용합니다.

        Examples:
            caller.cmd('polySphere', radius=1, name='mySphere')
            caller.cmd('select', 'pSphere1')
        """
        import maya.cmds as cmds
        func_name = args[0]
        func_args = args[1:]
        return getattr(cmds, func_name)(*func_args, **kwargs)

    # ── 씬 관련 ────────────────────────────────

    @require_maya
    def get_scene_path(self) -> Optional[str]:
        """
        현재 열려 있는 Maya 씬 파일의 전체 경로를 반환합니다.
        저장되지 않은 새 씬이면 빈 문자열을 반환합니다.

        Returns:
            씬 파일 경로 문자열 (예: "Y:/project/sc001/0010/scene.ma")
        """
        import maya.cmds as cmds
        return cmds.file(query=True, sceneName=True)

    @require_maya
    def get_scene_name(self) -> Optional[str]:
        """
        현재 열려 있는 Maya 씬 파일의 전체 경로를 반환합니다.
        저장되지 않은 새 씬이면 빈 문자열을 반환합니다.

        Returns:
            씬 파일 경로 문자열 (예: "Y:/project/sc001/0010/scene.ma")
        """
        import maya.cmds as cmds
        filepath = cmds.file(q=True, sn=True)
        filename = os.path.basename(filepath)
        return filename
    
    @require_maya
    def save_scene(self, path: Optional[str] = None, file_type: str = "mayaAscii") -> Optional[str]:
        """
        씬을 저장합니다. path를 지정하면 다른 이름으로 저장(Save As)합니다.

        Args:
            path:      저장할 경로. None이면 현재 경로에 덮어씁니다.
            file_type: "mayaAscii" | "mayaBinary"

        Returns:
            저장된 파일 경로

        Examples:
            caller.save_scene()  # 현재 경로에 저장
            caller.save_scene("/path/to/scene_v002.ma")
        """
        import maya.cmds as cmds
        if path:
            return cmds.file(rename=path) or cmds.file(save=True, type=file_type)
        return cmds.file(save=True, type=file_type)

    @require_maya
    def new_scene(self, force: bool = False) -> None:
        """
        새 씬을 엽니다.

        Args:
            force: True이면 저장 여부 확인 없이 강제로 새 씬을 엽니다.
        """
        import maya.cmds as cmds
        cmds.file(new=True, force=force)

    # ── 워크스페이스 / 경로 ─────────────────────

    @require_maya
    def get_workspace_root(self) -> Optional[str]:
        """
        현재 Maya 워크스페이스 루트 경로를 반환합니다.

        Returns:
            워크스페이스 루트 경로 (예: "Y:/project/")
        """
        import maya.cmds as cmds
        return cmds.workspace(query=True, rootDirectory=True)

    @require_maya
    def set_workspace(self, path: str) -> None:
        """
        Maya 워크스페이스를 지정 경로로 변경합니다.

        Args:
            path: 워크스페이스 루트 경로

        Examples:
            caller.set_workspace("Y:/project/season01/ep005/")
        """
        import maya.cmds as cmds
        cmds.workspace(path, openWorkspace=True)

    # ── 네임스페이스 / 선택 ─────────────────────

    @require_maya
    def get_selection(self) -> list:
        """현재 선택된 오브젝트 목록을 반환합니다."""
        import maya.cmds as cmds
        return cmds.ls(selection=True) or []

    @require_maya
    def run_python_in_maya(self, code: str) -> Any:
        """
        문자열로 전달된 파이썬 코드를 Maya 의 Python 인터프리터에서 실행합니다.
        MEL의 python() 함수에 해당합니다.

        Args:
            code: 실행할 Python 코드 문자열

        Examples:
            caller.run_python_in_maya("import maya.cmds as cmds; print(cmds.ls())")
        """
        import maya.mel as mel
        safe_code = code.replace('"', '\\"').replace('\n', '\\n')
        return mel.eval(f'python("{safe_code}")')


# ──────────────────────────────────────────────
# 직접 실행 시 사용 예시
# ──────────────────────────────────────────────

if __name__ == "__main__":
    caller = MelCaller()

    print("Maya 환경 여부:", is_maya())

    # Maya 환경이 아닌 경우 아래는 None을 반환하고 경고를 출력합니다.
    scene = caller.get_scene_path()
    print("씬 경로:", scene)

    workspace = caller.get_workspace_root()
    print("워크스페이스:", workspace)

    # Maya 내부에서의 사용 예시:
    # ----------------------------
    # from core.mel_caller import MelCaller
    # caller = MelCaller()
    #
    # # 현재 씬 경로를 가져와서 툴의 씬넘버 바에 자동 입력하는 예:
    # scene_path = caller.get_scene_path()  # "Y:/proj/season01/ep005/sc010/0020/"
    #
    # # 씬을 지정 경로에 저장:
    # caller.save_scene("Y:/proj/season01/ep005/sc010/0020/scene_v001.ma")
    #
    # # 워크스페이스 변경:
    # caller.set_workspace("Y:/proj/season01/ep005/")
