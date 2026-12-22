# ddl_scene_finder/core/app_settings.py
"""
전역 설정(AppSettings)과 실행 상태(AppState) 저장.
Qt 의존성 없음. 순수 파이썬.

경로 기준
    APP_DIR     = 개발 중에는 저장소 루트, PyInstaller 빌드에서는 exe 가 있는 폴더
    CONFIG_ROOT = APP_DIR/config  (settings.ini, dcc.ini, projects/)
    빌드본의 config 는 _internal 이 아니라 exe 옆에 둡니다. 업데이트로 exe / _internal 을 바꿔도
    사용자 config 는 그대로 남도록, 배포본에는 예시 config(config_example)만 넣고
    ensure_config_root() 가 첫 실행 때 없는 것만 복사합니다 (기존 파일은 절대 덮어쓰지 않음).

AppSettings → config/settings.ini   (사용자가 Settings 다이얼로그에서 바꾸는 옵션)
    [GENERAL]
    config_dir     = 프로젝트 ini 디렉토리. 비우면 config/projects.
                     상대 경로는 config 폴더 기준 (예: projects, ../shared_projects)
                     없는 경로면 기본 config/projects 를 사용합니다.
    auto_copy      = yes | no   CREATE 로 폴더 생성 시 경로 자동 복사
                                (프로젝트 ini 의 default_auto_copy_file_path 가 있으면 그 값이 우선)
    initial_values = zero | last  시작 시 씬넘버: 초기값(0) / 마지막으로 SET 한 값
    theme          = fxgui 테마 이름 (기록용. 실제 테마는 Window > Theme 이 저장하는 fxgui 설정을 따름)

    [DCC]                         다른 프로그램(DCC) 창 제목으로 현재 씬 읽기 (standalone 전용)
    enabled               = yes | no
    mismatch              = ignore | switch | fill
                            현재 프로젝트 rule 과 맞지 않는 씬일 때
                            ignore: 무시하고 알림 / switch: 맞는 다른 프로젝트로 전환 / fill: SOURCE 에만 채움
    auto_refresh          = yes | no   마지막 DCC 창 제목을 주기적으로 다시 읽기 (뒤에 있어도)
    auto_refresh_interval = 초 (1 ~ 600)

AppState → 사용자 폴더의 state.json  (툴이 자동으로 기록하는 값. 저장소를 더럽히지 않도록 분리)
    { "last_project": "project01.ini",
      "values": { "project01.ini": {"season": 1, ...}, ... } }
"""

from __future__ import annotations

import configparser
import json
import os
import shutil
import sys
from typing import Dict, List, Optional

_SOURCE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IS_FROZEN = bool(getattr(sys, "frozen", False))

# 사용자 파일(config)의 기준 폴더: 빌드본은 exe 옆, 개발 중에는 저장소 루트
APP_DIR = os.path.dirname(os.path.abspath(sys.executable)) if IS_FROZEN else _SOURCE_ROOT
# 프로그램과 함께 배포되는 읽기 전용 리소스 (빌드본은 _internal)
_BUNDLE_DIR = getattr(sys, "_MEIPASS", _SOURCE_ROOT)

CONFIG_ROOT = os.path.join(APP_DIR, "config")
EXAMPLE_CONFIG_ROOT = os.path.join(_BUNDLE_DIR, "config_example")
INI_GUIDE_PATH = os.path.join(_BUNDLE_DIR, "docs", "ini_guide.md")


def _find_app_icon() -> str:
    """창 / 작업 표시줄 아이콘: img/icon.ico, 없으면 img/icon.png. 둘 다 없으면 빈 문자열."""
    for name in ("icon.ico", "icon.png"):
        path = os.path.join(_BUNDLE_DIR, "img", name)
        if os.path.isfile(path):
            return path
    return ""


APP_ICON_PATH = _find_app_icon()
DEFAULT_PROJECTS_SUBDIR = "projects"

DEFAULT_CONFIG_DIR = os.path.join(CONFIG_ROOT, DEFAULT_PROJECTS_SUBDIR)
DEFAULT_SETTINGS_PATH = os.path.join(CONFIG_ROOT, "settings.ini")
DEFAULT_DCC_REGISTRY_PATH = os.path.join(CONFIG_ROOT, "dcc.ini")

INITIAL_VALUES_ZERO = "zero"
INITIAL_VALUES_LAST = "last"
INITIAL_VALUES_MODES = (INITIAL_VALUES_ZERO, INITIAL_VALUES_LAST)

DCC_MISMATCH_IGNORE = "ignore"
DCC_MISMATCH_SWITCH = "switch"
DCC_MISMATCH_FILL = "fill"
DCC_MISMATCH_MODES = (DCC_MISMATCH_IGNORE, DCC_MISMATCH_SWITCH, DCC_MISMATCH_FILL)

DCC_REFRESH_INTERVAL_RANGE = (1, 600)

_SECTION = "GENERAL"
_DCC_SECTION = "DCC"


def resolve_config_dir(value: str) -> str:
    """설정값 → 프로젝트 ini 디렉토리 절대 경로. 빈 값은 기본값, 상대 경로는 config 폴더 기준."""
    value = (value or "").strip()
    if not value:
        return DEFAULT_CONFIG_DIR
    value = os.path.expandvars(os.path.expanduser(value))
    if not os.path.isabs(value):
        value = os.path.join(CONFIG_ROOT, value)
    return os.path.normpath(value)


def to_config_relative(path: str) -> str:
    """config 폴더 안의 경로면 config 기준 상대 경로로, 아니면 그대로 돌려줍니다. (설정 저장용)"""
    path = os.path.normpath(path)
    try:
        relative = os.path.relpath(path, CONFIG_ROOT)
    except ValueError:  # 드라이브가 다름
        return path
    return path if relative.startswith("..") else relative


def ensure_config_root(
    config_root: str = CONFIG_ROOT, example_root: str = EXAMPLE_CONFIG_ROOT
) -> List[str]:
    """
    config 폴더에 없는 항목(dcc.ini, settings.ini, projects/ 등 최상위 항목)만 예시 config 에서 복사합니다.
    이미 있는 파일 / 폴더는 건드리지 않습니다. 복사한 항목의 경로 목록을 돌려줍니다.
    """
    if not os.path.isdir(example_root):
        return []
    copied = []
    os.makedirs(config_root, exist_ok=True)
    for name in sorted(os.listdir(example_root)):
        source = os.path.join(example_root, name)
        target = os.path.join(config_root, name)
        if os.path.exists(target):
            continue
        try:
            if os.path.isdir(source):
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        except OSError as e:
            print(f"[ddl_scene_finder] 예시 config 복사 실패: {target} ({e})")
            continue
        copied.append(target)
    return copied


def _default_state_path() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "ddl_scene_finder", "state.json")


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


class AppSettings:
    """config/settings.ini 읽기/쓰기."""

    def __init__(self, path: str = DEFAULT_SETTINGS_PATH):
        self.path = path
        self.config_dir: str = ""  # 비우면 config/projects, 상대 경로는 config 폴더 기준
        self.auto_copy: bool = True
        self.initial_values: str = INITIAL_VALUES_ZERO
        self.theme: str = "dark"
        self.dcc_enabled: bool = True
        self.dcc_mismatch: str = DCC_MISMATCH_IGNORE
        self.dcc_auto_refresh: bool = False
        self.dcc_auto_refresh_interval: int = 3
        self.load()

    @property
    def resolved_config_dir(self) -> str:
        """config_dir 의 절대 경로. 없는 경로면 기본 경로(config/projects)를 사용합니다."""
        path = resolve_config_dir(self.config_dir)
        return path if os.path.isdir(path) else DEFAULT_CONFIG_DIR

    @property
    def remember_last_values(self) -> bool:
        return self.initial_values == INITIAL_VALUES_LAST

    def load(self) -> None:
        if not os.path.isfile(self.path):
            return
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser.read(self.path, encoding="utf-8")
        if parser.has_section(_SECTION):
            general = parser[_SECTION]
            self.config_dir = general.get("config_dir", "").strip()
            self.auto_copy = general.getboolean("auto_copy", fallback=True)
            mode = general.get("initial_values", INITIAL_VALUES_ZERO).strip().lower()
            self.initial_values = mode if mode in INITIAL_VALUES_MODES else INITIAL_VALUES_ZERO
            self.theme = general.get("theme", self.theme)

        if parser.has_section(_DCC_SECTION):
            dcc = parser[_DCC_SECTION]
            self.dcc_enabled = dcc.getboolean("enabled", fallback=True)
            mismatch = dcc.get("mismatch", DCC_MISMATCH_IGNORE).strip().lower()
            self.dcc_mismatch = mismatch if mismatch in DCC_MISMATCH_MODES else DCC_MISMATCH_IGNORE
            self.dcc_auto_refresh = dcc.getboolean("auto_refresh", fallback=False)
            try:
                interval = int(dcc.get("auto_refresh_interval", "3"))
            except ValueError:
                interval = 3
            low, high = DCC_REFRESH_INTERVAL_RANGE
            self.dcc_auto_refresh_interval = min(max(interval, low), high)

    def save(self) -> None:
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser[_SECTION] = {
            "config_dir": self.config_dir,
            "auto_copy": _yes_no(self.auto_copy),
            "initial_values": self.initial_values,
            "theme": self.theme,
        }
        parser[_DCC_SECTION] = {
            "enabled": _yes_no(self.dcc_enabled),
            "mismatch": self.dcc_mismatch,
            "auto_refresh": _yes_no(self.dcc_auto_refresh),
            "auto_refresh_interval": str(self.dcc_auto_refresh_interval),
        }
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            parser.write(f)


class AppState:
    """마지막 프로젝트 / 프로젝트별 마지막 씬넘버 / 창 상태(메모칸 높이)를 json 으로 보관합니다."""

    def __init__(self, path: Optional[str] = None):
        self.path = path or _default_state_path()
        self.last_project: Optional[str] = None
        self.note_height = 0  # 메모칸 높이 (0 = 기본 높이)
        self._values: Dict[str, dict] = {}
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(data, dict):
            self.last_project = data.get("last_project")
            values = data.get("values")
            self._values = values if isinstance(values, dict) else {}
            note_height = data.get("note_height")
            self.note_height = note_height if isinstance(note_height, int) else 0

    def save(self) -> None:
        data = {"last_project": self.last_project, "values": self._values, "note_height": self.note_height}
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError as e:
            print(f"[ddl_scene_finder] 상태 저장 실패: {e}")

    def get_values(self, project_key: str) -> dict:
        return dict(self._values.get(project_key) or {})

    def set_values(self, project_key: str, values: dict) -> None:
        self._values[project_key] = dict(values)

    def rename_project(self, old_key: str, new_key: str) -> None:
        """프로젝트 ini 파일 이름이 바뀌었을 때 저장된 값 / 마지막 프로젝트를 새 이름으로 옮깁니다."""
        if old_key in self._values:
            self._values[new_key] = self._values.pop(old_key)
        if self.last_project == old_key:
            self.last_project = new_key
