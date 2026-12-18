# ddl_scene_finder/core/app_settings.py
"""
전역 설정(AppSettings)과 실행 상태(AppState) 저장.
Qt 의존성 없음. 순수 파이썬.

AppSettings → config/settings.ini   (사용자가 Settings 다이얼로그에서 바꾸는 옵션)
    [GENERAL]
    config_dir     = 프로젝트 ini 디렉토리 (비었거나 없는 경로면 기본 config/projects)
    auto_copy      = yes | no   CREATE 로 폴더 생성 시 경로 자동 복사
                                (프로젝트 ini 의 default_auto_copy_file_path 가 있으면 그 값이 우선)
    initial_values = zero | last  시작 시 씬넘버: 초기값(0) / 마지막으로 SET 한 값
    theme          = fxgui 테마 이름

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
from typing import Dict, Optional

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_CONFIG_DIR = os.path.join(_ROOT_DIR, "config", "projects")
DEFAULT_SETTINGS_PATH = os.path.join(_ROOT_DIR, "config", "settings.ini")
DEFAULT_DCC_REGISTRY_PATH = os.path.join(_ROOT_DIR, "config", "dcc.ini")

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


def _default_state_path() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "ddl_scene_finder", "state.json")


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


class AppSettings:
    """config/settings.ini 읽기/쓰기."""

    def __init__(self, path: str = DEFAULT_SETTINGS_PATH):
        self.path = path
        self.config_dir: str = DEFAULT_CONFIG_DIR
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
        """설정된 config_dir 이 유효하지 않으면 기본 경로를 사용합니다."""
        return self.config_dir if os.path.isdir(self.config_dir) else DEFAULT_CONFIG_DIR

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
            self.config_dir = general.get("config_dir", "").strip() or DEFAULT_CONFIG_DIR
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
    """마지막 프로젝트 / 프로젝트별 마지막 씬넘버를 json 으로 보관합니다."""

    def __init__(self, path: Optional[str] = None):
        self.path = path or _default_state_path()
        self.last_project: Optional[str] = None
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

    def save(self) -> None:
        data = {"last_project": self.last_project, "values": self._values}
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
