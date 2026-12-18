# ddl_scene_finder/core/path_resolver.py
r"""
rule 문자열 안의 {token:format} 표현식을 실제 값으로 치환합니다.
Qt 의존성 없음. 순수 파이썬.

지원 토큰 문법:
  {name:000}   → 숫자를 자릿수(0의 개수)만큼 zero-pad
  {name:a}     → 문자열 그대로 삽입
  {name?:000}  → optional: 값이 비어 있으면 토큰 전체를 '' 로 대체
  {*}          → 와일드카드. 경로 생성 시에는 제거, glob 용도일 때는 '*' 유지

사용 예:
  values = {"season": 1, "episode": 5, "scene": 10, "shot": 20, "shotname": ""}
  resolve_rule(r"Y:\proj\ep{season:0}{episode:00}\sc{scene:000}\{shot:0000}{shotname?:a}", values)
  # → r"Y:\proj\ep105\sc010\0020"
"""

from __future__ import annotations

import re
from typing import Dict, Union

# {name:fmt} | {name?:fmt} | {*}
TOKEN_PATTERN = re.compile(
    r"\{(?:(?P<wildcard>\*)|(?P<name>[a-zA-Z_]+)(?P<optional>\?)?:(?P<fmt>[0a-zA-Z*]+))\}"
)

_ZERO_PAD_FORMAT = re.compile(r"0+")


def is_zero_pad_format(fmt: str) -> bool:
    return _ZERO_PAD_FORMAT.fullmatch(fmt) is not None


def format_value(value: Union[int, str], fmt: str) -> str:
    """'000' 류 포맷은 자릿수만큼 zero-pad, 그 외에는 문자열 그대로."""
    if is_zero_pad_format(fmt):
        try:
            return str(int(value)).zfill(len(fmt))
        except (ValueError, TypeError):
            return str(value)
    return str(value)


def resolve_rule(rule: str, values: Dict[str, Union[int, str]], for_glob: bool = False) -> str:
    """
    rule 의 모든 토큰을 values 로 치환합니다.

    Args:
        rule:     ini 에서 읽은 rule 문자열
        values:   씬넘버 필드 값 (숫자 필드는 int, 문자열 필드는 str)
        for_glob: True 이면 {*} 를 '*' 로 유지합니다.
    """
    def replace(match: re.Match) -> str:
        if match.group("wildcard"):
            return "*" if for_glob else ""
        value = values.get(match.group("name"), "")
        if match.group("optional") and value in ("", None):
            return ""
        return format_value(value, match.group("fmt"))

    return TOKEN_PATTERN.sub(replace, rule)


def resolve_all_rules(rules: Dict[str, str], values: dict) -> Dict[str, str]:
    """PathEntry.rules 전체를 {rule_key: resolved} 로 변환합니다."""
    return {key: resolve_rule(rule, values) for key, rule in rules.items()}
