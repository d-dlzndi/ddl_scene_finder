# ddl_scene_finder/core/path_extractor.py
r"""
경로 / 씬 파일 경로 → 씬넘버 값 역추출.
Qt 의존성 없음. 순수 파이썬.

정방향:  values + rule       →  경로 문자열   (path_resolver)
역방향:  경로 문자열 + rule  →  values        (이 모듈)

─────────────────────────────────────────────────
두 종류의 rule 을 서로 다른 방식으로 검사합니다
─────────────────────────────────────────────────
1) 폴더 rule (rule, rule_wip ...)
   입력 경로의 "앞부분" 이 rule 과 일치하는지 검사합니다.
   rule 폴더 아래의 하위 폴더나 파일 경로를 넣어도 매칭됩니다.
     rule : Y:\01_scenes\season{season:00}\ep{season:0}{episode:00}\sc{scene:000}\
     입력 : Y:/01_scenes/season01/ep105/sc010/0020/hip/a.hip   → season=1, episode=5, scene=10

2) 파일명 rule (키가 'rule' 로 시작하고 'name' 으로 끝남: rule_file_name ...)
   입력 경로의 "파일 이름" 만 검사합니다 (확장자 제외).
   폴더 구조가 규칙과 달라도 파일 이름만으로 씬 번호를 추측할 수 있습니다.
     rule : pr{season:0}_{season:0}{episode:00}_{scene:000}_{shot:0000}{shotname?:a}{*}
     입력 : D:/temp/pr1_105_010_0020a_v003.hip                 → ..., shot=20, shotname='a'

두 결과가 모두 있으면 파일명 rule 의 값이 우선합니다.
같은 종류에서 여러 rule 이 매칭되면 가장 많은 필드를 추출한 rule 을 사용합니다.

─────────────────────────────────────────────────
토큰 → 정규식
─────────────────────────────────────────────────
  {season:00}    →  \d{2}          (자릿수 고정: 연속 토큰 'ep{season:0}{episode:00}' 경계 구분)
  {shotname?:a}  →  [a-zA-Z0-9]+   (optional 이면 전체가 생략 가능)
  {*}            →  폴더 rule: [^\\/]*?   파일명 rule: .*?
  경로 구분자    →  [\\/]  ('\' 와 '/' 모두 허용, 대소문자 무시)

같은 필드가 여러 번 등장하면(season) 모든 위치의 값이 일치할 때만 매칭으로 인정합니다.
"""

from __future__ import annotations

import functools
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote

from core.ini_parser import FIELD_TYPE_NUMBER, ProjectConfig
from core.path_resolver import TOKEN_PATTERN, is_zero_pad_format

_SEPARATORS = "\\/"
_SEPARATOR_REGEX = r"[\\/]"


# ──────────────────────────────────────────────
# 결과 모델
# ──────────────────────────────────────────────

@dataclass
class Extraction:
    """역추출 결과."""
    values: Dict[str, object] = field(default_factory=dict)
    folder_rule: Optional[str] = None  # 매칭된 폴더 rule 이름 (예: 'PATH_WORK.rule')
    name_rule: Optional[str] = None    # 매칭된 파일명 rule 이름

    def __bool__(self) -> bool:
        return bool(self.values)

    @property
    def matched_rules(self) -> List[str]:
        return [r for r in (self.folder_rule, self.name_rule) if r]


# ──────────────────────────────────────────────
# rule → 정규식 컴파일
# ──────────────────────────────────────────────

@dataclass(frozen=True)
class _CompiledRule:
    pattern: re.Pattern
    duplicates: Tuple[Tuple[str, str], ...]  # (alias 그룹명, 원래 필드명)


@functools.lru_cache(maxsize=256)
def _compile_rule(rule: str, is_name_rule: bool) -> _CompiledRule:
    duplicates: List[Tuple[str, str]] = []
    seen: set = set()
    parts: List[str] = []
    cursor = 0

    def add_literal(text: str) -> None:
        for ch in text:
            parts.append(_SEPARATOR_REGEX if ch in _SEPARATORS else re.escape(ch))

    for match in TOKEN_PATTERN.finditer(rule):
        add_literal(rule[cursor:match.start()])
        cursor = match.end()

        if match.group("wildcard"):
            parts.append(r".*?" if is_name_rule else r"[^\\/]*?")
            continue

        name, fmt = match.group("name"), match.group("fmt")
        inner = rf"\d{{{len(fmt)}}}" if is_zero_pad_format(fmt) else r"[a-zA-Z0-9]+"

        if name in seen:
            group_name = f"_dup{len(duplicates)}"
            duplicates.append((group_name, name))
        else:
            group_name = name
            seen.add(name)

        group = f"(?P<{group_name}>{inner})"
        parts.append(group + "?" if match.group("optional") else group)

    add_literal(rule[cursor:])

    if is_name_rule:
        pattern = rf"^{''.join(parts)}$"
    else:
        # 앞쪽이 rule 과 일치하고, 그 뒤는 구분자 또는 문자열 끝
        while parts and parts[-1] == _SEPARATOR_REGEX:
            parts.pop()
        pattern = rf"^{''.join(parts)}(?:{_SEPARATOR_REGEX}|$)"

    return _CompiledRule(re.compile(pattern, re.IGNORECASE), tuple(duplicates))


# ──────────────────────────────────────────────
# 단일 rule 매칭
# ──────────────────────────────────────────────

def _convert(raw: Optional[str], field_type: str):
    if raw is None:
        return ""
    if field_type == FIELD_TYPE_NUMBER:
        try:
            return int(raw)
        except ValueError:
            return raw
    return raw


def match_rule(
    rule: str,
    text: str,
    field_types: Dict[str, str],
    is_name_rule: bool = False,
) -> Optional[dict]:
    """
    rule 하나로 text 를 매칭해 추출한 값을 반환합니다. 실패 시 None.

    is_name_rule=False: text 는 경로 (앞부분 매칭)
    is_name_rule=True:  text 는 파일 이름 (전체 매칭)
    """
    try:
        compiled = _compile_rule(rule, is_name_rule)
    except re.error:
        return None

    m = compiled.pattern.match(text)
    if m is None:
        return None

    groups = m.groupdict()
    values = {
        name: _convert(raw, field_types.get(name, ""))
        for name, raw in groups.items()
        if not name.startswith("_dup")
    }

    # 같은 필드가 여러 번 나오면 모두 같은 값이어야 합니다. (예: season01 / ep1xx)
    for alias, name in compiled.duplicates:
        raw = groups.get(alias)
        if raw is None or values.get(name) in ("", None):
            continue
        if _convert(raw, field_types.get(name, "")) != values[name]:
            return None

    return values


# ──────────────────────────────────────────────
# 입력 정리
# ──────────────────────────────────────────────

def clean_path_input(text: str) -> str:
    """
    사용자 입력 경로를 정리합니다.
      - 앞뒤 공백, 따옴표 제거 (탐색기 '경로로 복사' 결과 대응)
      - file:/// URL → 로컬 경로
    """
    text = text.strip().strip('"').strip("'").strip()
    if text.lower().startswith("file:"):
        text = unquote(re.sub(r"^file:/*", "", text, flags=re.IGNORECASE))
        if not re.match(r"^[a-zA-Z]:", text):  # 드라이브 문자가 없으면 POSIX / UNC 경로
            text = "/" + text
    return text


def _file_name_candidates(path: str) -> List[str]:
    """파일명 rule 과 비교할 이름 후보: 확장자 제외 이름, 전체 이름."""
    base = re.split(r"[\\/]", path.rstrip(_SEPARATORS))[-1]
    if not base:
        return []
    stem, ext = os.path.splitext(base)
    return [stem, base] if ext else [base]


# ──────────────────────────────────────────────
# 프로젝트 전체 매칭
# ──────────────────────────────────────────────

def _best_match(
    candidates: List[Tuple[str, str]],
    texts: List[str],
    field_types: Dict[str, str],
    is_name_rule: bool,
) -> Tuple[Optional[str], dict]:
    """여러 rule 중 가장 많은 필드를 추출한 매칭을 고릅니다 (동률이면 먼저 나온 rule)."""
    best_label, best_values, best_score = None, {}, 0
    for label, rule in candidates:
        for text in texts:
            values = match_rule(rule, text, field_types, is_name_rule)
            if values is None:
                continue
            score = sum(1 for v in values.values() if v != "") or 1
            if score > best_score:
                best_label, best_values, best_score = label, values, score
            break  # 같은 rule 에서는 첫 번째로 매칭된 후보만 사용
    return best_label, best_values


def extract_values(source: str, config: ProjectConfig) -> Extraction:
    """
    경로(폴더 또는 씬 파일 경로)에서 씬넘버 값을 추출합니다.

    Returns:
        Extraction. 매칭이 없으면 values 가 빈 dict (bool 평가 시 False).
        rule 에 없는 필드는 values 에 포함되지 않습니다.
    """
    source = clean_path_input(source)
    if not source:
        return Extraction()

    folder_rules, name_rules = [], []
    for entry in config.paths:
        folder_rules += [(f"{entry.section_key}.{k}", r) for k, r in entry.folder_rules.items()]
        name_rules += [(f"{entry.section_key}.{k}", r) for k, r in entry.name_rules.items()]

    folder_label, folder_values = _best_match(
        folder_rules, [source], config.field_types, is_name_rule=False)
    name_label, name_values = _best_match(
        name_rules, _file_name_candidates(source), config.field_types, is_name_rule=True)

    values = dict(folder_values)
    for key, value in name_values.items():
        # 파일명 결과 우선. 단, 파일명에서 생략된 optional 값이 폴더 값을 지우지는 않습니다.
        if value != "" or key not in values:
            values[key] = value

    return Extraction(values=values, folder_rule=folder_label, name_rule=name_label)
