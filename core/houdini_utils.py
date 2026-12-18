# ddl_scene_finder/core/houdini_utils.py
"""
Houdini hou 모듈 래퍼.

Houdini 환경 밖에서 import 해도 안전하게 설계되어 있습니다.

사용 패턴:
    from core.houdini_utils import HoudiniUtils, require_houdini

    hou_utils = HoudiniUtils()

    # 현재 씬 경로 가져오기
    hip_path = hou_utils.get_hip_path()

    # 씬 저장
    hou_utils.save_hip()

    # OUT null 노드에서 렌더 실행
    hou_utils.render_node("/out/mantra1")
"""

from __future__ import annotations

import os
import functools
from typing import Any, Optional


# ──────────────────────────────────────────────
# 환경 감지
# ──────────────────────────────────────────────

def is_houdini() -> bool:
    """현재 실행 컨텍스트가 Houdini 인지 확인합니다."""
    try:
        import hou  # noqa: F401
        return True
    except ImportError:
        return False


def require_houdini(func):
    """
    Houdini 환경에서만 실행되어야 하는 메서드에 붙이는 데코레이터.
    Houdini 밖에서 호출하면 None을 반환하고 경고를 출력합니다.
    """
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        if not is_houdini():
            print(f"[HoudiniUtils] Warning: '{func.__name__}' 는 Houdini 환경에서만 동작합니다.")
            return None
        return func(*args, **kwargs)
    return wrapper


# ──────────────────────────────────────────────
# 메인 클래스
# ──────────────────────────────────────────────

class HoudiniUtils:
    """
    Houdini hou 모듈을 래핑하는 유틸리티 클래스.

    FX 파트에서 자주 사용하는 기능을 중심으로 구성했습니다.
    (캐시 경로 설정, ROP 렌더, 노드 파라미터 조작 등)
    """

    # ── HIP 씬 ─────────────────────────────────

    @require_houdini
    def get_hip_path(self) -> Optional[str]:
        """
        현재 열려 있는 .hip 파일의 전체 경로를 반환합니다.

        Returns:
            hip 파일 경로 (예: "Z:/geo_cache/ep105/sc010/0020/fx_cache.hip")
        """
        import hou
        return hou.hipFile.path()

    @require_houdini
    def get_hip_name(self) -> Optional[str]:
        """
        현재 .hip 파일의 이름만 반환합니다 (확장자 포함).

        Returns:
            파일명 (예: "fx_cache.hip")
        """
        import hou
        return hou.hipFile.basename()

    @require_houdini
    def save_hip(self, path: Optional[str] = None) -> None:
        """
        씬을 저장합니다. path를 지정하면 다른 이름으로 저장합니다.

        Args:
            path: 저장 경로. None이면 현재 경로에 덮어씁니다.

        Examples:
            hou_utils.save_hip()
            hou_utils.save_hip("Z:/geo_cache/ep105/sc010/0020/fx_v002.hip")
        """
        import hou
        if path:
            hou.hipFile.save(path)
        else:
            hou.hipFile.save()

    @require_houdini
    def get_fps(self) -> Optional[float]:
        """현재 씬의 FPS 값을 반환합니다."""
        import hou
        return hou.fps()

    @require_houdini
    def get_frame_range(self) -> Optional[tuple]:
        """
        현재 씬의 프레임 범위를 (start, end) 튜플로 반환합니다.

        Returns:
            (start_frame, end_frame) 예: (1001, 1120)
        """
        import hou
        return hou.playbar.playbackRange()

    # ── 노드 조작 ──────────────────────────────

    @require_houdini
    def get_node(self, node_path: str):
        """
        노드 경로로 hou.Node 객체를 가져옵니다.

        Args:
            node_path: 노드 경로 (예: "/obj/fx_geo", "/out/sim_cache")

        Returns:
            hou.Node 또는 None (경로가 없으면)

        Examples:
            node = hou_utils.get_node("/out/sim_cache")
        """
        import hou
        return hou.node(node_path)

    @require_houdini
    def set_parm(self, node_path: str, parm_name: str, value: Any) -> bool:
        """
        노드의 파라미터 값을 설정합니다.

        Args:
            node_path:  노드 경로
            parm_name:  파라미터 이름 (예: "file", "use_dop_output")
            value:      설정할 값

        Returns:
            성공 여부

        Examples:
            # 캐시 파일 경로 파라미터 설정
            hou_utils.set_parm("/obj/dopnet/filecache1", "file",
                               "Z:/geo_cache/ep105/sc010/0020/$F.bgeo.sc")
        """
        import hou
        node = hou.node(node_path)
        if node is None:
            print(f"[HoudiniUtils] 노드를 찾을 수 없습니다: {node_path}")
            return False
        parm = node.parm(parm_name)
        if parm is None:
            print(f"[HoudiniUtils] 파라미터를 찾을 수 없습니다: {parm_name}")
            return False
        parm.set(value)
        return True

    @require_houdini
    def get_parm(self, node_path: str, parm_name: str) -> Any:
        """
        노드의 파라미터 값을 가져옵니다.

        Args:
            node_path:  노드 경로
            parm_name:  파라미터 이름

        Returns:
            파라미터의 현재 값 (eval() 된 결과)
        """
        import hou
        node = hou.node(node_path)
        if node is None:
            return None
        parm = node.parm(parm_name)
        return parm.eval() if parm else None

    # ── ROP / 렌더 / 시뮬레이션 ────────────────

    @require_houdini
    def render_node(
        self,
        node_path: str,
        frame_range: Optional[tuple] = None,
        verbose: bool = True,
    ) -> None:
        """
        ROP 노드를 실행합니다 (렌더, 캐시 출력 등).

        Args:
            node_path:    ROP 노드 경로 (예: "/out/mantra1", "/out/filecache1")
            frame_range:  (start, end, step) 튜플. None이면 씬 전체 범위 사용.
            verbose:      True이면 렌더 진행 상태를 출력합니다.

        Examples:
            # 씬 전체 프레임 렌더
            hou_utils.render_node("/out/mantra1")

            # 지정 프레임 범위만 렌더
            hou_utils.render_node("/out/filecache1", frame_range=(1001, 1050, 1))
        """
        import hou
        node = hou.node(node_path)
        if node is None:
            print(f"[HoudiniUtils] ROP 노드를 찾을 수 없습니다: {node_path}")
            return

        if frame_range is not None:
            node.render(frame_range=frame_range, verbose=verbose)
        else:
            node.render(verbose=verbose)

    # ── 경로 / 변수 ────────────────────────────

    @require_houdini
    def get_houdini_var(self, var_name: str) -> Optional[str]:
        """
        Houdini 내장 변수를 가져옵니다.

        Args:
            var_name: 변수명 (예: "HIP", "JOB", "HFS", "HOME")

        Returns:
            변수 값 문자열

        Examples:
            hip_dir = hou_utils.get_houdini_var("HIP")
            job_dir = hou_utils.get_houdini_var("JOB")
        """
        import hou
        return hou.getenv(var_name)

    @require_houdini
    def set_job_path(self, path: str) -> None:
        """
        $JOB 변수를 지정 경로로 설정합니다.
        파이프라인에서 씬 경로 변경 시 $JOB도 함께 갱신할 때 사용합니다.

        Args:
            path: 새 JOB 경로

        Examples:
            hou_utils.set_job_path("Z:/geo_cache/ep105/")
        """
        import hou
        hou.putenv("JOB", path)
        hou.hscript(f'setenv JOB="{path}"')

    @require_houdini
    def expand_path(self, path_with_vars: str) -> Optional[str]:
        """
        $HIP, $JOB 등 Houdini 변수가 포함된 경로를 실제 경로로 치환합니다.

        Args:
            path_with_vars: Houdini 변수 포함 경로 (예: "$HIP/cache/$F.bgeo.sc")

        Returns:
            치환된 경로 문자열

        Examples:
            real_path = hou_utils.expand_path("$HIP/render/$F4.exr")
        """
        import hou
        return hou.expandString(path_with_vars)

    @require_houdini
    def get_main_window(self):
        """
        Houdini 메인 윈도우의 QWidget을 반환합니다.
        툴 윈도우 parent 지정에 사용합니다.

        Returns:
            QWidget (Houdini 메인 윈도우)
        """
        import hou
        return hou.qt.mainWindow()


# ──────────────────────────────────────────────
# 직접 실행 시 사용 예시
# ──────────────────────────────────────────────

if __name__ == "__main__":
    utils = HoudiniUtils()

    print("Houdini 환경 여부:", is_houdini())

    # Houdini 환경이 아닌 경우 아래는 None을 반환하고 경고를 출력합니다.
    hip = utils.get_hip_path()
    print("HIP 경로:", hip)

    frame_range = utils.get_frame_range()
    print("프레임 범위:", frame_range)

    # Houdini 내부에서의 사용 예시:
    # ----------------------------
    # from core.houdini_utils import HoudiniUtils
    # hou_utils = HoudiniUtils()
    #
    # # $JOB을 툴에서 선택한 경로로 설정
    # hou_utils.set_job_path("Z:/geo_cache/ep105/sc010/")
    #
    # # filecache1 노드의 파일 경로를 툴 경로 기반으로 업데이트
    # hou_utils.set_parm(
    #     "/obj/dopnet/filecache1", "file",
    #     "Z:/geo_cache/ep105/sc010/0020/$F.bgeo.sc"
    # )
    #
    # # 시뮬레이션 캐시 ROP 실행
    # hou_utils.render_node("/out/sim_cache", frame_range=(1001, 1120, 1))
