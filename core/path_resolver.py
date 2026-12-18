# ddl_scene_finder/core/path_resolver.py
"""
rule 문자열 안의 {token:format} 표현식을 실제 값으로 치환합니다.
Qt 의존성 없음. 순수 파이썬.

지원 토큰 문법:
  {name:000}   → 숫자를 자릿수(0의 개수)만큼 zero-pad
  {name:a}     → 문자열 그대로 삽입
  {name?:000}  → optional: 값이 빈 문자열이면 토큰 전체를 '' 로 대체
  {*}          → glob 와일드카드. 경로 생성 시에는 제거, 매칭 시에는 '*' 유지

사용 예:
  resolver = PathResolver()
  values = {"season": 1, "episode": 5, "scene": 10, "shot": 20, "shotname": ""}
  result = resolver.resolve(
      rule=r"Y:\\proj\\season{season:00}\\ep{season:0}{episode:00}\\sc{scene:000}\\{shot:0000}{shotname?:a}\\",
      values=values,
  )
  # → r"Y:\\proj\\season01\\ep15\\sc010\\0020\\"
"""

import re
import os
from typing import Union

# {token:format} または {token?:format} にマッチする正規表現
_TOKEN_PATTERN = re.compile(
    r"\{(?P<optional>\*|(?P<name>[a-zA-Z_]+)(?P<opt>\?)?\:(?P<fmt>[0a-zA-Z*]+))\}"
)


class PathResolver:

    def resolve(
        self,
        rule: str,
        values: dict,
        for_glob: bool = False,
    ) -> str:
        """
        rule 문자열의 모든 토큰을 values 딕셔너리 기반으로 치환합니다.

        Args:
            rule:     ini에서 읽어온 rule 문자열
            values:   씬넘버 필드 현재값. 숫자 필드는 int, 문자열 필드는 str.
            for_glob: True이면 {*}를 '*'로 유지 (경로 탐색용).
                      False이면 {*}를 제거 (경로 생성용).
        Returns:
            치환 완료된 경로 문자열
        """
        def replace_token(match: re.Match) -> str:
            # {*} 처리
            if match.group("optional") == "*":
                return "*" if for_glob else ""

            name = match.group("name")
            is_optional = match.group("opt") is not None
            fmt = match.group("fmt")

            raw_value = values.get(name, "")

            # optional이고 값이 비어있으면 토큰 전체 제거
            if is_optional and (raw_value == "" or raw_value is None):
                return ""

            return self._format_value(raw_value, fmt)

        return _TOKEN_PATTERN.sub(replace_token, rule)

    def _format_value(self, value: Union[int, str], fmt: str) -> str:
        """
        fmt 규칙에 따라 value를 문자열로 포맷합니다.
          '000' → 숫자를 자릿수만큼 zero-pad
          'a'   → 문자열 그대로
        """
        if re.fullmatch(r"0+", fmt):
            # 자릿수 = fmt의 길이
            width = len(fmt)
            try:
                return str(int(value)).zfill(width)
            except (ValueError, TypeError):
                return str(value)
        else:
            # 알파벳 포맷 → 문자열 그대로
            return str(value)

    def path_exists(self, resolved_path: str) -> bool:
        """치환된 경로가 실제 존재하는지 확인합니다."""
        return os.path.exists(resolved_path)

    def create_directory(self, resolved_path: str) -> bool:
        """
        경로에 해당하는 디렉토리를 재귀적으로 생성합니다.
        이미 존재하면 True를 반환합니다.
        """
        try:
            os.makedirs(resolved_path, exist_ok=True)
            return True
        except OSError:
            return False


# ──────────────────────────────────────────────
# 편의 함수: rule dict 전체를 한 번에 resolve
# ──────────────────────────────────────────────

def resolve_all_rules(rules: dict, values: dict) -> dict:
    """
    PathEntry.rules 딕셔너리 전체를 resolve해서 {key: resolved_path} 를 반환합니다.
    rule_file_name 같은 파일명 규칙도 포함됩니다.
    """
    resolver = PathResolver()
    return {key: resolver.resolve(rule_str, values) for key, rule_str in rules.items()}
