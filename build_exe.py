# ddl_scene_finder/build_exe.py
"""
PyInstaller를 사용한 standalone exe 빌드 스크립트.

실행:
    python build_exe.py

결과물:
    dist/ddl_scene_finder/ddl_scene_finder.exe  (Windows)
    dist/ddl_scene_finder/ddl_scene_finder      (Linux/macOS)

요구사항:
    pip install pyinstaller

PyInstaller 선택 이유:
    - cx_Freeze, Nuitka 등과 비교해 VFX 파이썬 환경(PySide2/6 혼재)에서
      가장 안정적인 경험을 보여줍니다.
    - --onedir 모드를 권장합니다. --onefile은 실행 시 임시 압축 해제로
      인해 툴 특성상 첫 실행이 매우 느립니다.

fxgui 사용 시 주의:
    fxgui가 이미지/아이콘 리소스를 패키지 내부 경로로 로드합니다.
    아래 스크립트의 datas 항목에 fxgui 이미지 디렉토리를 포함해야 합니다.
"""

import subprocess
import sys
import os
import shutil

# ──────────────────────────────────────────────
# 경로 설정
# ──────────────────────────────────────────────

ROOT = os.path.dirname(os.path.abspath(__file__))
ENTRY_POINT = os.path.join(ROOT, "main.py")
DIST_DIR = os.path.join(ROOT, "dist")
BUILD_DIR = os.path.join(ROOT, "build")
APP_NAME = "ddl_scene_finder"


def find_fxgui_images() -> str:
    """
    설치된 fxgui 패키지의 이미지 디렉토리를 찾아 datas 인자 형식으로 반환합니다.
    fxgui가 없으면 빈 문자열을 반환합니다.
    """
    try:
        import fxgui
        fxgui_root = os.path.dirname(fxgui.__file__)
        img_src = os.path.join(fxgui_root, "images")
        if os.path.isdir(img_src):
            # PyInstaller datas 형식: "src;dest" (Windows) / "src:dest" (Linux/macOS)
            sep = ";" if sys.platform == "win32" else ":"
            return f'--add-data={img_src}{sep}fxgui/images'
    except ImportError:
        pass
    return ""


def build():
    pyinstaller_path = shutil.which("pyinstaller")
    if pyinstaller_path is None:
        print("[build_exe] PyInstaller가 설치되어 있지 않습니다.")
        print("  pip install pyinstaller")
        sys.exit(1)

    # ── PyInstaller 인자 구성 ──────────────────
    args = [
        pyinstaller_path,
        ENTRY_POINT,
        "--name", APP_NAME,
        "--distpath", DIST_DIR,
        "--workpath", BUILD_DIR,
        "--noconfirm",          # 기존 dist 덮어쓰기 확인 생략
        "--onedir",             # 단일 폴더 배포 (--onefile보다 실행 속도 빠름)
        "--clean",              # 빌드 전 캐시 제거
        # config 디렉토리를 번들에 포함
        f"--add-data={os.path.join(ROOT, 'config')}{';' if sys.platform == 'win32' else ':'}config",
    ]

    # Windows 콘솔 창 숨기기 (GUI 툴이므로)
    if sys.platform == "win32":
        args.append("--noconsole")

    # fxgui 이미지 리소스 추가 (설치된 경우)
    fxgui_data = find_fxgui_images()
    if fxgui_data:
        args.append(fxgui_data)
        print(f"[build_exe] fxgui 이미지 포함: {fxgui_data}")

    # ── 빌드 실행 ──────────────────────────────
    print(f"[build_exe] 빌드 시작: {' '.join(args)}\n")
    result = subprocess.run(args, cwd=ROOT)

    if result.returncode == 0:
        exe_dir = os.path.join(DIST_DIR, APP_NAME)
        print(f"\n[build_exe] 빌드 완료: {exe_dir}")
        if sys.platform == "win32":
            print(f"  실행: {os.path.join(exe_dir, APP_NAME + '.exe')}")
        else:
            print(f"  실행: {os.path.join(exe_dir, APP_NAME)}")
    else:
        print(f"\n[build_exe] 빌드 실패 (returncode={result.returncode})")
        sys.exit(result.returncode)


if __name__ == "__main__":
    build()
