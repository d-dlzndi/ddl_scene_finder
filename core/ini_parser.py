# ddl_scene_finder/core/ini_parser.py
"""
ini 파일을 읽어 툴이 사용할 데이터 모델로 변환합니다.
Qt 의존성 없음. 순수 파이썬.

핵심 데이터 구조:
  ProjectConfig
  ├── settings: dict          (SETTING 섹션)
  ├── rules: dict[str, str]   (RULE 섹션: 필드명 → 'number' | 'string')
  └── paths: list[PathEntry]  (category 순서 그대로)

  PathEntry
  ├── section_key: str        (ini 섹션명, 예: 'PATH_WORK')
  ├── title: str              (UI 표시 이름)
  ├── rules: dict[str, str]   (rule, rule_wip, rule_file_name 등)
  └── options: dict[str, str] (create_folder_button 등 나머지 키)
"""

import configparser
import os
from dataclasses import dataclass, field
from typing import Optional


# ──────────────────────────────────────────────
# 데이터 모델
# ──────────────────────────────────────────────

@dataclass
class PathEntry:
    """ini의 PATH_* 섹션 하나를 표현합니다."""
    section_key: str                          # e.g. "PATH_WORK"
    title: str                                # UI 표시용 이름
    rules: dict = field(default_factory=dict) # key가 'rule'로 시작하는 항목
    options: dict = field(default_factory=dict) # 나머지 설정값

    @property
    def create_folder_button(self) -> bool:
        return self.options.get("create_folder_button", "no").lower() == "yes"


@dataclass
class ProjectConfig:
    """ini 파일 전체를 표현합니다."""
    source_path: str                              # 로드된 ini 파일 경로
    settings: dict = field(default_factory=dict)  # SETTING 섹션
    rules: dict = field(default_factory=dict)     # RULE 섹션 (필드명 → 타입)
    paths: list = field(default_factory=list)     # PathEntry 리스트 (category 순)

    @property
    def title(self) -> str:
        return self.settings.get("default_title", os.path.basename(self.source_path))

    @property
    def auto_copy(self) -> bool:
        return self.settings.get("default_auto_copy_file_path", "no").lower() == "yes"

    @property
    def start_frame(self) -> int:
        try:
            return int(self.settings.get("default_start_frame", "1"))
        except ValueError:
            return 1


# ──────────────────────────────────────────────
# 파서
# ──────────────────────────────────────────────

class IniParser:
    """
    configparser 기반 파서.

    configparser 기본 동작에서 한 가지만 수정합니다:
    - 키 이름 소문자 변환 비활성화 (optionxform = str)
    - 세미콜론(;) 인라인 주석 지원은 configparser 기본값으로 처리됨
    """

    def __init__(self):
        self._parser = configparser.ConfigParser(
            inline_comment_prefixes=(";",),  # 인라인 주석 지원
            comment_prefixes=(";", "#"),
        )
        # 키 이름 대소문자 보존 (rule_wip 등을 그대로 유지)
        self._parser.optionxform = str

    def load(self, ini_path: str) -> ProjectConfig:
        """ini 파일을 읽어 ProjectConfig를 반환합니다."""
        if not os.path.isfile(ini_path):
            raise FileNotFoundError(f"ini 파일을 찾을 수 없습니다: {ini_path}")

        self._parser.read(ini_path, encoding="utf-8")
        config = ProjectConfig(source_path=ini_path)

        self._parse_setting(config)
        self._parse_rule(config)
        self._parse_paths(config)

        return config

    # ── 섹션별 파싱 ──────────────────────────────

    def _parse_setting(self, config: ProjectConfig):
        if "SETTING" in self._parser:
            config.settings = dict(self._parser["SETTING"])

    def _parse_rule(self, config: ProjectConfig):
        if "RULE" in self._parser:
            config.rules = dict(self._parser["RULE"])

    def _parse_paths(self, config: ProjectConfig):
        """
        category 키에서 섹션 순서를 읽은 뒤,
        해당 섹션들을 PathEntry로 변환합니다.
        """
        category_raw = config.settings.get("category", "")
        # 콤마 구분, 공백 제거
        category_keys = [k.strip() for k in category_raw.split(",") if k.strip()]

        for key in category_keys:
            if key not in self._parser:
                continue  # ini에 정의되지 않은 섹션은 건너뜀

            section = dict(self._parser[key])
            title = section.pop("title", key)

            # 'rule'로 시작하는 키 → rules dict
            rules = {k: v for k, v in section.items() if k.startswith("rule")}
            # 나머지 → options dict
            options = {k: v for k, v in section.items() if not k.startswith("rule")}

            config.paths.append(PathEntry(
                section_key=key,
                title=title,
                rules=rules,
                options=options,
            ))


# ──────────────────────────────────────────────
# ini 파일 목록 스캔 유틸
# ──────────────────────────────────────────────

def find_ini_files(directory: str) -> list:
    """
    지정 디렉토리에서 .ini 파일 경로 목록을 반환합니다.
    드롭다운 목록 구성에 사용됩니다.
    """
    if not os.path.isdir(directory):
        return []
    return sorted([
        os.path.join(directory, f)
        for f in os.listdir(directory)
        if f.lower().endswith(".ini")
    ])
