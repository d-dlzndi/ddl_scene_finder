# ddl_scene_finder/core/ini_parser.py
"""
프로젝트 ini 파일을 툴이 사용할 데이터 모델로 변환합니다.
Qt 의존성 없음. 순수 파이썬.

데이터 구조:
  ProjectConfig
  ├── settings: dict[str, str]        ([SETTING] 섹션)
  ├── fields:   dict[str, FieldSpec]  ([RULE] 섹션, 정의 순서 유지)
  └── paths:    list[PathEntry]       (category 순서 그대로)

  FieldSpec  ([RULE] 의 한 줄)
      shot              = number          → 기본값 0 (string 이면 '')
      frame_range_end   = number (101)    → 수정 가능한 기본값 101
      frame_range_start = number "101"    → 고정값 101 (표시만, 수정/복사 불가)
  프로젝트를 바꿀 때 이름이 같은 필드는 값을 이어받지만, 기본값이 명시된 필드는 기본값으로 초기화됩니다.

  이름이 'range_start' / 'range_end' 로 끝나는 필드는 같은 접두어끼리 묶여
  UI 에서 범위(시작 - 끝)로 표시됩니다. (예: frame_range_start + frame_range_end → FRAME)

  PathEntry
  ├── section_key: str             (ini 섹션명, 예: 'PATH_WORK')
  ├── title:       str             (UI 표시 이름)
  ├── rules:       dict[str, str]  ('rule' 로 시작하는 키: rule, rule_wip, rule_file_name ...)
  └── options:     dict[str, str]  (create_folder_button 등 나머지 키)

rule 키 분류:
  - 'rule' 로 시작하는 키만 rule 로 취급합니다.
  - 그중 'name' 으로 끝나는 키(rule_file_name 등)는 "파일명 rule" 입니다.
    폴더 경로가 아니라 씬 파일 이름 자체에 적용되는 규칙이므로,
    존재 여부 검사나 경로 역추출에서 폴더 rule 과 다르게 다룹니다.
"""

from __future__ import annotations

import configparser
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Union

from core.project_note import NOTE_KEY, unescape_note

FIELD_TYPE_NUMBER = "number"
FIELD_TYPE_STRING = "string"

_SECTION_SETTING = "SETTING"
_SECTION_RULE = "RULE"

RANGE_START_SUFFIX = "range_start"
RANGE_END_SUFFIX = "range_end"

# number | number (101) | number "101"
_FIELD_SPEC_PATTERN = re.compile(
    r'^\s*(?P<type>\w+)\s*(?:"(?P<fixed>[^"]*)"|\((?P<default>[^)]*)\))?\s*$'
)

FieldValue = Union[int, str]


def is_rule_key(key: str) -> bool:
    """ini 키가 경로/파일명 rule 인지 판별합니다."""
    return key.startswith("rule")


def is_name_rule_key(key: str) -> bool:
    """rule 키가 파일명 rule(예: rule_file_name) 인지 판별합니다."""
    return is_rule_key(key) and key.endswith("name")


def _parse_bool(value: Optional[str]) -> Optional[bool]:
    if value is None:
        return None
    return value.strip().lower() in ("yes", "true", "1", "on")


# ──────────────────────────────────────────────
# 데이터 모델
# ──────────────────────────────────────────────

@dataclass(frozen=True)
class FieldSpec:
    """[RULE] 섹션의 필드 하나."""
    name: str
    type: str
    default: FieldValue
    fixed: bool = False             # "값": default 로 고정 (표시만, 수정/복사 불가)
    explicit_default: bool = False  # ini 에 (값) 또는 "값" 으로 기본값이 명시됨

    @property
    def is_number(self) -> bool:
        return self.type == FIELD_TYPE_NUMBER


@dataclass(frozen=True)
class RangeSpec:
    """시작/끝 필드 한 쌍. label 은 공통 접두어 (frame_range_start → 'frame')."""
    label: str
    start: str
    end: str


def split_field_spec(raw: str) -> Optional[Tuple[str, Optional[str], Optional[str]]]:
    """
    'number (101)' → ('number', '101', None), 'number "101"' → ('number', None, '101').
    (타입, 수정 가능한 기본값, 고정값). 형식이 틀리면 None.
    """
    match = _FIELD_SPEC_PATTERN.match(raw)
    if match is None:
        return None
    return match.group("type"), match.group("default"), match.group("fixed")


def parse_field_spec(name: str, raw: str) -> FieldSpec:
    """'number', 'number (101)', 'number "101"' 형식을 해석합니다. 형식이 틀리면 string 필드."""
    match = _FIELD_SPEC_PATTERN.match(raw)
    if match is None:
        return FieldSpec(name, FIELD_TYPE_STRING, "")

    ftype = FIELD_TYPE_NUMBER if match.group("type").lower() == FIELD_TYPE_NUMBER else FIELD_TYPE_STRING
    fixed = match.group("fixed") is not None
    raw_default = match.group("fixed") if fixed else match.group("default")

    if ftype == FIELD_TYPE_NUMBER:
        try:
            default: FieldValue = int(raw_default.strip()) if raw_default else 0
        except ValueError:
            default = 0
    else:
        default = raw_default if raw_default is not None else ""
    return FieldSpec(name, ftype, default, fixed, explicit_default=raw_default is not None)


def group_fields(fields: Dict[str, FieldSpec]) -> Tuple[List[str], List[RangeSpec]]:
    """
    필드를 일반 필드와 범위 쌍으로 나눕니다.
    짝이 없는 *_range_start / *_range_end 는 일반 필드로 취급합니다.
    """
    def prefix_of(name: str, suffix: str) -> Optional[str]:
        return name[: -len(suffix)] if name.endswith(suffix) else None

    ranges: List[RangeSpec] = []
    paired: set = set()
    for name in fields:
        prefix = prefix_of(name, RANGE_START_SUFFIX)
        end_name = None if prefix is None else prefix + RANGE_END_SUFFIX
        if end_name in fields:
            label = prefix.rstrip("_") or "range"
            ranges.append(RangeSpec(label, name, end_name))
            paired.update((name, end_name))

    plain = [name for name in fields if name not in paired]
    return plain, ranges

@dataclass
class PathEntry:
    """ini 의 PATH_* 섹션 하나를 표현합니다."""
    section_key: str
    title: str
    rules: Dict[str, str] = field(default_factory=dict)
    options: Dict[str, str] = field(default_factory=dict)

    @property
    def create_folder_button(self) -> bool:
        return bool(_parse_bool(self.options.get("create_folder_button", "no")))

    @property
    def folder_rules(self) -> Dict[str, str]:
        return {k: v for k, v in self.rules.items() if not is_name_rule_key(k)}

    @property
    def name_rules(self) -> Dict[str, str]:
        return {k: v for k, v in self.rules.items() if is_name_rule_key(k)}


@dataclass
class ProjectConfig:
    """프로젝트 ini 파일 하나를 표현합니다."""
    source_path: str
    settings: Dict[str, str] = field(default_factory=dict)
    fields: Dict[str, FieldSpec] = field(default_factory=dict)
    paths: List[PathEntry] = field(default_factory=list)

    @property
    def field_types(self) -> Dict[str, str]:
        """필드명 → 'number' | 'string'."""
        return {name: spec.type for name, spec in self.fields.items()}

    @property
    def key(self) -> str:
        """프로젝트 식별자 (ini 파일명). 상태 저장 등에 사용합니다."""
        return os.path.basename(self.source_path)

    @property
    def title(self) -> str:
        return self.settings.get("default_title", self.key)

    @property
    def note(self) -> str:
        """[SETTING] note (프로젝트 메모). 이스케이프(\\n 등)를 풀어 돌려줍니다."""
        return unescape_note(self.settings.get(NOTE_KEY, ""))

    @property
    def auto_copy(self) -> Optional[bool]:
        """
        CREATE 로 폴더 생성 시 경로 자동 복사 여부.
        ini 에 값이 없으면 None (→ 전역 설정을 따름).
        """
        return _parse_bool(self.settings.get("default_auto_copy_file_path"))

    def default_values(self) -> dict:
        """모든 필드를 ini 에 정의된 기본값(없으면 0 / 빈 문자열)으로 채운 dict."""
        return {name: spec.default for name, spec in self.fields.items()}


# ──────────────────────────────────────────────
# 파서
# ──────────────────────────────────────────────

def _new_config_parser() -> configparser.ConfigParser:
    parser = configparser.ConfigParser(
        inline_comment_prefixes=(";",),
        comment_prefixes=(";", "#"),
        interpolation=None,  # 경로 안의 '%' 를 보간 문법으로 해석하지 않도록
    )
    parser.optionxform = str  # 키 대소문자 보존
    return parser


def load_project_config(ini_path: str) -> ProjectConfig:
    """
    ini 파일을 읽어 ProjectConfig 를 반환합니다.

    호출마다 새 ConfigParser 를 사용합니다.
    (같은 파서를 재사용하면 이전 ini 의 섹션/키가 남아 프로젝트 간에 섞입니다.)
    """
    if not os.path.isfile(ini_path):
        raise FileNotFoundError(f"ini 파일을 찾을 수 없습니다: {ini_path}")

    parser = _new_config_parser()
    parser.read(ini_path, encoding="utf-8")

    config = ProjectConfig(source_path=ini_path)
    if parser.has_section(_SECTION_SETTING):
        config.settings = dict(parser[_SECTION_SETTING])
    if parser.has_section(_SECTION_RULE):
        config.fields = {
            name: parse_field_spec(name, raw)
            for name, raw in parser[_SECTION_RULE].items()
        }
    config.paths = _parse_path_entries(parser, config.settings.get("category", ""))
    return config


def _parse_path_entries(parser: configparser.ConfigParser, category: str) -> List[PathEntry]:
    """category 에 나열된 순서대로 PATH 섹션을 PathEntry 로 변환합니다."""
    entries = []
    for section_key in (k.strip() for k in category.split(",")):
        if not section_key or not parser.has_section(section_key):
            continue
        section = dict(parser[section_key])
        title = section.pop("title", section_key)
        entries.append(PathEntry(
            section_key=section_key,
            title=title,
            rules={k: v for k, v in section.items() if is_rule_key(k)},
            options={k: v for k, v in section.items() if not is_rule_key(k)},
        ))
    return entries


class IniParser:
    """하위 호환용 래퍼. 새 코드에서는 load_project_config() 를 사용하세요."""

    def load(self, ini_path: str) -> ProjectConfig:
        return load_project_config(ini_path)


def read_project_title(ini_path: str) -> str:
    """[SETTING] default_title 만 읽습니다. 없거나 읽을 수 없으면 빈 문자열. (목록 표시용)"""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(ini_path, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeDecodeError):
        return ""
    return parser.get(_SECTION_SETTING, "default_title", fallback="").strip()


def project_display_label(ini_path: str) -> str:
    """
    프로젝트 목록 표시 문자열: '표시 이름  (파일 이름)'. 경로 섹션 목록의 '작업  (PATH_WORK)' 과 같은 형식.
    표시 이름이 없거나 파일 이름과 같으면 파일 이름만.
    """
    name = os.path.splitext(os.path.basename(ini_path))[0]
    title = read_project_title(ini_path)
    return f"{title}  ({name})" if title and title != name else name


def find_ini_files(directory: str) -> List[str]:
    """디렉토리 안의 .ini 파일 경로 목록 (이름순)."""
    if not directory or not os.path.isdir(directory):
        return []
    return sorted(
        os.path.join(directory, name)
        for name in os.listdir(directory)
        if name.lower().endswith(".ini")
    )
