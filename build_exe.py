# ddl_scene_finder/build_exe.py
"""
PyInstaller를 사용한 standalone exe 빌드 스크립트.

실행 (반드시 프로젝트 .venv 의 파이썬으로):
    uv run python build_exe.py                     # dist/ddl_scene_finder/
    uv run python build_exe.py --zip               # + dist/ddl_scene_finder-<버전>.zip (+ .sha256)
    uv run python build_exe.py --version 1.2.3     # core/version.py 를 이 버전으로 바꾼 뒤 빌드 (CI 용)

결과물:
    dist/ddl_scene_finder/
    ├── ddl_scene_finder.exe
    ├── _internal/              파이썬 / PySide6 / fxgui / 예시 config (config_example)
    │   └── updater/ddl_scene_finder_updater.exe   자동 업데이트 설치기
    └── config/                 ← 빌드에는 없음. 첫 실행 때 예시 config 에서 만들어짐 (exe 옆)

config 를 exe 옆에 두는 이유:
    사용자가 고치는 파일(settings.ini, dcc.ini, projects/*.ini)이 _internal 안에 있으면
    새 버전으로 바꿀 때 같이 덮어써집니다. 배포본에는 config 폴더를 넣지 않고,
    앱이 첫 실행 때 없는 항목만 config_example 에서 복사합니다 (core.app_settings.ensure_config_root).

PySide 가 설치되지 않은 PC:
    .venv 의 파이썬으로 PyInstaller 를 실행해야 .venv 의 PySide6 / fxgui 가 통째로 번들됩니다.
    (PATH 의 다른 pyinstaller 를 쓰면 다른 파이썬 환경이 번들되어 패키지가 빠질 수 있음)
    PyInstaller 는 dev 의존성입니다: uv sync 로 설치됩니다.

fxgui:
    fxgui 는 qss / 아이콘 / 이미지 / style.yaml 을 패키지 내부 경로에서 읽으므로 데이터 파일 전체를 포함한 뒤,
    쓰지 않는 아이콘을 지웁니다 (prune_fxgui_icons). 약 16,800 → 2,400 파일.
      - material 아이콘은 fxgui 기본 스타일(round)만 남김 (다른 4개 스타일 삭제)
      - fontawesome / simple / beacon 라이브러리 삭제 (앱 / fxgui 가 쓰지 않음)
      - dcc 라이브러리(fxgui 위젯이 사용), stylesheet_* (qss 가 사용)는 유지
    앱에서 아이콘은 fxicons.get_icon / set_icon 의 기본값(material, round)으로만 쓸 것.

아이콘:
    exe 아이콘은 img/icon.ico. 실행 중 창 아이콘용으로 img/icon.ico, icon.png 와 ini 작성 가이드(docs/)도
    _internal 에 함께 넣습니다 (core.app_settings.APP_ICON_PATH / INI_GUIDE_PATH).

콘솔 인코딩:
    GitHub Actions(windows-latest)의 콘솔은 cp1252 라 한국어 출력에서 UnicodeEncodeError 가 납니다.
    시작할 때 stdout / stderr 를 UTF-8 로 바꿉니다.

자동 업데이트:
    1. 설치기 updater/ddl_updater.py 를 --onefile --noconsole exe 로 먼저 빌드 (표준 라이브러리만 → 수 MB)
    2. 본 앱 빌드에 _internal/updater/ 로 넣음 (교체 대상이 exe + _internal 뿐이므로 설치기도 같이 업데이트됨)
    3. --zip 이면 zip 의 SHA-256 을 <zip>.sha256 으로 저장 (릴리스에 같이 올려 앱이 다운로드를 검증)

PyInstaller 선택 이유:
    --onedir 모드를 사용합니다. --onefile 은 실행할 때마다 임시 폴더에 압축을 풀어 첫 실행이 느립니다.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
ENTRY_POINT = os.path.join(ROOT, "main.py")
DIST_DIR = os.path.join(ROOT, "dist")
BUILD_DIR = os.path.join(ROOT, "build")
VERSION_FILE = os.path.join(ROOT, "core", "version.py")
EXAMPLE_CONFIG_DIR = os.path.join(ROOT, "config_example")
IMG_DIR = os.path.join(ROOT, "img")
EXE_ICON = os.path.join(IMG_DIR, "icon.ico")
BUNDLED_IMAGES = ("icon.ico", "icon.png")       # 실행 중 창 아이콘 (img/ 로 번들)
DOCS_DIR = os.path.join(ROOT, "docs")            # ini 작성 가이드 (docs/ 로 번들)
APP_NAME = "ddl_scene_finder"

# 자동 업데이트 설치기 (이름 / 위치는 core.update_installer 와 같아야 함)
from core.update_installer import UPDATER_BUNDLE_DIR, UPDATER_EXE_NAME  # noqa: E402
UPDATER_SCRIPT = os.path.join(ROOT, "updater", "ddl_updater.py")
UPDATER_DIST_DIR = os.path.join(BUILD_DIR, "updater_dist")

# 번들에 필요 없는 / 섞이면 안 되는 패키지 (다른 Qt 바인딩, DCC 전용 모듈)
EXCLUDED_MODULES = (
    "PyQt5", "PyQt6", "PySide2", "tkinter",
    "pymel", "maya", "hou",
)

# 빌드 후 지우는 fxgui 아이콘 (prune_fxgui_icons)
FXGUI_UNUSED_ICON_LIBRARIES = ("fontawesome", "simple", "beacon")
FXGUI_MATERIAL_STYLE = "round"   # fxgui material 기본 스타일. 이 스타일만 남김

_VERSION_PATTERN = re.compile(r'^APP_VERSION = "(?P<version>[^"]*)"$', re.MULTILINE)


def _use_utf8_console() -> None:
    """한국어 출력이 cp1252 / cp949 콘솔에서 깨지거나 예외가 나지 않도록 UTF-8 로 출력합니다."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _data_arg(source: str, dest: str) -> str:
    """PyInstaller --add-data 인자. 구분자는 Windows ';' / 그 외 ':'."""
    separator = ";" if sys.platform == "win32" else ":"
    return f"--add-data={source}{separator}{dest}"


def read_version() -> str:
    with open(VERSION_FILE, encoding="utf-8") as f:
        match = _VERSION_PATTERN.search(f.read())
    if match is None:
        sys.exit(f"[build_exe] {VERSION_FILE} 에서 APP_VERSION 을 찾을 수 없습니다.")
    return match.group("version")


def write_version(version: str) -> None:
    """core/version.py 의 APP_VERSION 만 바꿉니다."""
    with open(VERSION_FILE, encoding="utf-8") as f:
        text = f.read()
    text, count = _VERSION_PATTERN.subn(f'APP_VERSION = "{version}"', text)
    if count != 1:
        sys.exit(f"[build_exe] {VERSION_FILE} 의 APP_VERSION 을 바꿀 수 없습니다.")
    with open(VERSION_FILE, "w", encoding="utf-8") as f:
        f.write(text)


def check_environment() -> None:
    """빌드에 쓰는 파이썬에 PyInstaller / PySide6 / fxgui 가 있는지 확인합니다."""
    missing = [name for name in ("PyInstaller", "PySide6", "fxgui") if importlib.util.find_spec(name) is None]
    if missing:
        print(f"[build_exe] 이 파이썬({sys.executable})에 {', '.join(missing)} 이(가) 없습니다.")
        print("  프로젝트 .venv 로 실행하세요:  uv sync  →  uv run python build_exe.py")
        sys.exit(1)
    if sys.prefix == sys.base_prefix:
        print(f"[build_exe] 경고: 가상환경이 아닌 파이썬입니다 ({sys.executable}).")


def build_updater() -> str:
    """설치기를 단일 exe 로 빌드하고 경로를 반환합니다."""
    name = os.path.splitext(UPDATER_EXE_NAME)[0]
    args = [
        sys.executable, "-m", "PyInstaller",
        UPDATER_SCRIPT,
        "--name", name,
        "--distpath", UPDATER_DIST_DIR,
        "--workpath", os.path.join(BUILD_DIR, "updater_work"),
        "--specpath", BUILD_DIR,
        "--noconfirm",
        "--onefile",
        "--clean",
    ]
    if os.path.isfile(EXE_ICON):
        args += ["--icon", EXE_ICON]
    if sys.platform == "win32":
        args.append("--noconsole")
    print(f"[build_exe] 설치기 빌드: {' '.join(args)}\n")
    result = subprocess.run(args, cwd=ROOT)
    path = os.path.join(UPDATER_DIST_DIR, UPDATER_EXE_NAME)
    if result.returncode != 0 or not os.path.isfile(path):
        print(f"\n[build_exe] 설치기 빌드 실패 (returncode={result.returncode})")
        sys.exit(result.returncode or 1)
    return path


def pyinstaller_args(updater_path: str) -> list:
    args = [
        sys.executable, "-m", "PyInstaller",
        ENTRY_POINT,
        "--name", APP_NAME,
        "--distpath", DIST_DIR,
        "--workpath", BUILD_DIR,
        "--specpath", BUILD_DIR,   # .spec 파일이 저장소 루트에 생기지 않도록
        "--noconfirm",
        "--onedir",
        "--clean",
        "--collect-data", "fxgui",
        _data_arg(EXAMPLE_CONFIG_DIR, "config_example"),
        _data_arg(DOCS_DIR, "docs"),
        _data_arg(updater_path, UPDATER_BUNDLE_DIR),
    ]
    images = [os.path.join(IMG_DIR, name) for name in BUNDLED_IMAGES]
    args += [_data_arg(path, "img") for path in images if os.path.isfile(path)]
    if os.path.isfile(EXE_ICON):
        args += ["--icon", EXE_ICON]
    else:
        print(f"[build_exe] 경고: {EXE_ICON} 가 없어 기본 아이콘으로 빌드합니다.")
    for module in EXCLUDED_MODULES:
        args += ["--exclude-module", module]
    if sys.platform == "win32":
        args.append("--noconsole")
    return args


def prune_fxgui_icons(app_dir: str) -> int:
    """번들된 fxgui 아이콘 중 쓰지 않는 라이브러리 / material 스타일을 지우고, 지운 파일 수를 반환합니다."""
    icons_dir = os.path.join(app_dir, "_internal", "fxgui", "icons")
    if not os.path.isdir(icons_dir):
        print(f"[build_exe] 경고: {icons_dir} 가 없어 아이콘 정리를 건너뜁니다.")
        return 0

    removed = 0
    for library in FXGUI_UNUSED_ICON_LIBRARIES:
        library_dir = os.path.join(icons_dir, library)
        if os.path.isdir(library_dir):
            removed += sum(len(files) for _, _, files in os.walk(library_dir))
            shutil.rmtree(library_dir)

    keep_name = f"{FXGUI_MATERIAL_STYLE}.svg"
    material_svg_dir = os.path.join(icons_dir, "material", "svg")
    for icon_dir, _, files in os.walk(material_svg_dir):
        for name in files:
            if name != keep_name:
                os.remove(os.path.join(icon_dir, name))
                removed += 1
    return removed


def count_files(directory: str) -> int:
    return sum(len(files) for _, _, files in os.walk(directory))


def make_zip(app_dir: str, version: str) -> str:
    """dist/<앱>-<버전>.zip. 압축 안 최상위 폴더는 앱 이름 (config 폴더는 없음)."""
    base = os.path.join(DIST_DIR, f"{APP_NAME}-{version}")
    return shutil.make_archive(base, "zip", root_dir=DIST_DIR, base_dir=os.path.basename(app_dir))


def write_checksum(path: str) -> str:
    """<파일>.sha256 에 'sha256sum' 형식(<해시> *<파일 이름>)으로 저장하고 그 경로를 반환합니다."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    checksum_path = path + ".sha256"
    with open(checksum_path, "w", encoding="ascii", newline="\n") as f:
        f.write(f"{digest.hexdigest()} *{os.path.basename(path)}\n")
    return checksum_path


def build(version: str | None, zip_output: bool) -> None:
    check_environment()
    if version:
        write_version(version.lstrip("v"))
    version = read_version()

    print(f"[build_exe] 버전 {version}, 파이썬 {sys.executable}")
    args = pyinstaller_args(build_updater())
    print(f"[build_exe] 빌드 시작: {' '.join(args)}\n")
    result = subprocess.run(args, cwd=ROOT)
    if result.returncode != 0:
        print(f"\n[build_exe] 빌드 실패 (returncode={result.returncode})")
        sys.exit(result.returncode)

    app_dir = os.path.join(DIST_DIR, APP_NAME)
    removed = prune_fxgui_icons(app_dir)
    exe_name = APP_NAME + (".exe" if sys.platform == "win32" else "")
    print(f"\n[build_exe] 빌드 완료: {app_dir}")
    print(f"  fxgui 미사용 아이콘 {removed}개 삭제 → 전체 {count_files(app_dir)}개 파일")
    print(f"  실행: {os.path.join(app_dir, exe_name)}")
    print("  config 폴더는 첫 실행 때 exe 옆에 만들어집니다.")
    if zip_output:
        zip_path = make_zip(app_dir, version)
        print(f"  zip: {zip_path}")
        print(f"  체크섬: {write_checksum(zip_path)}")


def main() -> None:
    _use_utf8_console()
    parser = argparse.ArgumentParser(description=f"{APP_NAME} exe 빌드")
    parser.add_argument("--version", help="core/version.py 를 이 버전으로 바꾼 뒤 빌드 (예: 1.2.3 또는 v1.2.3)")
    parser.add_argument("--zip", action="store_true", help="빌드 후 dist 에 배포용 zip 생성")
    args = parser.parse_args()
    build(args.version, args.zip)


if __name__ == "__main__":
    main()
