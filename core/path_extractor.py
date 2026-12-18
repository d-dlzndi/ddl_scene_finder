# ddl_scene_finder/core/path_extractor.py
r"""
경로 문자열 → current_values 역방향 파싱 확장.

기존 ini_parser.py / path_resolver.py 를 수정하지 않고,
IniParser와 PathResolver 각각에 메서드를 monkey-patch 방식으로 주입합니다.

import 한 번으로 두 클래스가 확장됩니다:
    import core.path_extractor  # noqa  ← 이 줄만 추가하면 됨

또는 인스턴스 없이 독립 함수로도 사용할 수 있습니다:
    from core.path_extractor import extract_values_from_path

─────────────────────────────────────────────────
역방향 파싱 원리
─────────────────────────────────────────────────
정방향:  current_values + rule  →  경로 문자열
역방향:  경로 문자열 + rule     →  current_values

rule 패턴의 각 토큰을 정규식 캡처 그룹으로 변환합니다.

    {season:00}    ->  (?P<season>\d{2})
    {episode:00}   ->  (?:\d{2})        <- 동일 이름 두 번째 등장은 non-capturing
    {shotname?:a}  ->  (?P<shotname>[a-zA-Z0-9]+)?   <- optional
    {*}            ->  .*?              <- non-greedy 0자 이상, 캡처 없음

백슬래시, 점 등 정규식 특수문자는 re.escape로 먼저 이스케이프한 뒤
토큰 플레이스홀더를 복원합니다.

─────────────────────────────────────────────────
경로 / 파일명 자동 판별
─────────────────────────────────────────────────
입력 문자열이 '/' 또는 '\' 를 포함하면 경로(폴더/파일경로)로,
포함하지 않으면 파일명 패턴(rule_file_name 등)으로 간주합니다.

Linux/macOS에서도 윈도우 경로(Y:\...) 를 올바르게 판별하기 위해
os.sep 대신 두 구분자 모두를 명시적으로 검사합니다.

─────────────────────────────────────────────────
여러 rule 중 매칭 우선순위
─────────────────────────────────────────────────
모든 PathEntry의 rule을 category 순 → rule 키 등록 순으로 순회하며
첫 번째로 매칭되는 것을 사용합니다.

rule에 존재하지 않는 필드(예: rule_wip에는 scene이 없음)는
역방향으로 추출할 수 없으므로 current_values의 기존 값이 유지됩니다.
"""

from __future__ import annotations

import os
import re
from typing import Optional, Dict, Tuple

from core.ini_parser import IniParser, ProjectConfig
from core.path_resolver import PathResolver, _TOKEN_PATTERN


# ──────────────────────────────────────────────
# 내부 헬퍼
# ──────────────────────────────────────────────

def _has_path_separator(s: str) -> bool:
    """
    플랫폼과 무관하게 경로 구분자 포함 여부를 판별합니다.
    윈도우 경로(Y:\\...)를 Linux에서 입력받아도 올바르게 처리합니다.
    """
    return "/" in s or "\\" in s


def _rule_to_regex(rule: str) -> Tuple[re.Pattern, list]:
    """
    rule 문자열을 정규식 패턴으로 변환합니다.

    Returns:
        (compiled_pattern, ordered_names)
        ordered_names: 토큰 등장 순서대로 이름 목록
                       두 번째 이후 동일 이름 또는 {*} 는 None.
    """
    seen_names: set = set()
    ordered_names: list = []
    placeholders: list = []   # (placeholder_marker, regex_fragment)

    def token_to_placeholder(match: re.Match) -> str:
        marker = f"\x00TOKEN{len(placeholders)}\x00"

        if match.group("optional") == "*":
            # 경로 rule에서는 "임의의 1자 이상 문자열" 이지만,
            # rule_file_name처럼 {*}가 suffix 자리에 오면 0자도 허용해야 합니다.
            # non-greedy 0자 이상으로 처리합니다.
            placeholders.append((marker, r".*?"))
            ordered_names.append(None)
            return marker

        name = match.group("name")
        is_optional = match.group("opt") is not None
        fmt = match.group("fmt")

        # 포맷에 따라 캡처 내용 결정.
        # 자릿수를 {n}으로 고정해서 "ep{season:0}{episode:00}" 같은
        # 연속 토큰에서도 경계를 정확히 구분합니다.
        if re.fullmatch(r"0+", fmt):
            width = len(fmt)
            # 자릿수 고정: 딱 width 자리의 숫자
            inner = rf"\d{{{width}}}"
        else:
            # 알파벳 포맷: 1자 이상의 영숫자
            inner = r"[a-zA-Z0-9]+"

        if name not in seen_names:
            # 첫 등장: named capture group
            fragment = f"(?P<{name}>{inner})?" if is_optional else f"(?P<{name}>{inner})"
            seen_names.add(name)
        else:
            # 이후 등장: Python re는 같은 이름의 named group을 허용하지 않으므로
            # non-capturing group으로 처리 (첫 번째 캡처값을 재사용)
            fragment = f"(?:{inner})?" if is_optional else f"(?:{inner})"

        placeholders.append((marker, fragment))
        ordered_names.append(name if name not in seen_names else None)
        return marker

    # 1단계: 토큰을 플레이스홀더로 치환
    rule_with_placeholders = _TOKEN_PATTERN.sub(token_to_placeholder, rule)

    # 2단계: 리터럴 부분 이스케이프
    escaped = re.escape(rule_with_placeholders)

    # 3단계: 이스케이프된 플레이스홀더를 정규식으로 복원
    for marker, fragment in placeholders:
        escaped = escaped.replace(re.escape(marker), fragment)

    # 경로 끝 구분자는 있어도 없어도 허용
    stripped = escaped.rstrip(re.escape("\\")).rstrip(re.escape("/"))
    pattern_str = rf"^{stripped}[/\\]?$"

    return re.compile(pattern_str, re.IGNORECASE), ordered_names


def _extract_from_rule(
    rule: str,
    path_string: str,
    rule_types: Dict[str, str],
) -> Optional[dict]:
    """
    단일 rule에 대해 path_string 매칭을 시도합니다.

    Args:
        rule:        ini에서 읽어온 rule 문자열
        path_string: 매칭할 경로 또는 파일명 문자열
        rule_types:  ProjectConfig.rules (필드명 → 'number' | 'string')

    Returns:
        매칭 성공 시 추출된 값 dict, 실패 시 None
        예: {'season': 1, 'episode': 5, 'scene': 10, 'shot': 20, 'shotname': ''}
    """
    try:
        pattern, _ = _rule_to_regex(rule)
    except re.error:
        return None

    s = os.path.normpath(path_string)
    print(s)
    print(pattern)
    m = pattern.match(s)
    if m is None:
        return None

    extracted: dict = {}
    for name, raw in m.groupdict().items():
        if raw is None:
            # optional 토큰이 매칭되지 않은 경우
            extracted[name] = ""
            continue

        field_type = rule_types.get(name, "string")
        if field_type == "number":
            try:
                extracted[name] = int(raw)
            except ValueError:
                extracted[name] = raw
        else:
            extracted[name] = raw

    return extracted


# ──────────────────────────────────────────────
# 독립 함수 (클래스 없이도 사용 가능)
# ──────────────────────────────────────────────

def extract_values_from_path(
    path_string: str,
    project_config: ProjectConfig,
    current_values: dict,
) -> dict:
    """
    경로(또는 파일명) 문자열에서 씬넘버 값을 추출해
    current_values를 갱신한 복사본을 반환합니다.

    매칭되는 rule이 없으면 current_values를 그대로 반환합니다.
    기존 current_values는 변경되지 않습니다 (새 dict 반환).

    Args:
        path_string:     사용자가 입력한 경로 또는 파일명 문자열
                         예: r"Y:\\01_scenes\\season01\\ep105\\sc010\\0020\\"
                             "pr1_105_010_0020"
        project_config:  IniParser.load()가 반환한 ProjectConfig
        current_values:  SceneNumberBar.get_values() 등에서 받은 현재 필드값 dict

    Returns:
        갱신된 values dict (새 객체). 매칭 실패 시 current_values 복사본.

    Examples:
        from core.path_extractor import extract_values_from_path

        config = IniParser().load("config/projects/project01.ini")
        values = {'season': 0, 'episode': 0, 'scene': 0, 'shot': 0, 'shotname': ''}

        new_values = extract_values_from_path(
            r"Y:\\01_scenes\\season01\\ep105\\sc010\\0020\\",
            config,
            values,
        )
        # → {'season': 1, 'episode': 5, 'scene': 10, 'shot': 20, 'shotname': ''}
    """
    rule_types = project_config.rules
    has_sep = _has_path_separator(path_string)
    new_values = dict(current_values)

    for path_entry in project_config.paths:
        for rule_key, rule_str in path_entry.rules.items():
            is_filename_rule = rule_key.endswith("name")

            # 경로 입력 → 파일명 rule 건너뜀 / 파일명 입력 → 경로 rule 건너뜀
            if is_filename_rule and has_sep:
                continue
            if not is_filename_rule and not has_sep:
                continue

            extracted = _extract_from_rule(rule_str, path_string, rule_types)
            if extracted is not None:
                before_values = dict(new_values)
                before_values.update(extracted)
                for key in before_values.keys():
                    before_value = new_values.get(key, None)
                    if before_value is None:
                        new_values[key] = before_values[key]
                        continue
                    field_type = rule_types.get(key, "string")
                    if field_type == "number":
                        if new_values[key] < before_values[key]:
                            new_values[key] = before_values[key]
                            continue

    return dict(new_values)


# ──────────────────────────────────────────────
# IniParser 확장 메서드 (monkey-patch)
# ──────────────────────────────────────────────

def _ini_parser_extract_values(
    self: IniParser,
    path_string: str,
    project_config: ProjectConfig,
    current_values: dict,
) -> dict:
    """
    IniParser에 주입되는 역방향 파싱 메서드.

    Examples:
        parser = IniParser()
        config = parser.load("config/projects/project01.ini")
        new_values = parser.extract_values(path_string, config, current_values)
    """
    return extract_values_from_path(path_string, project_config, current_values)

IniParser.extract_values = _ini_parser_extract_values


# ──────────────────────────────────────────────
# PathResolver 확장 메서드 (monkey-patch)
# ──────────────────────────────────────────────

def _path_resolver_extract(
    self: PathResolver,
    rule: str,
    path_string: str,
    rule_types: dict,
) -> Optional[dict]:
    """
    PathResolver에 주입되는 단일 rule 역방향 파싱 메서드.

    Examples:
        resolver = PathResolver()
        result = resolver.extract(
            rule=r"Y:\\proj\\season{season:00}\\ep{season:0}{episode:00}\\",
            path_string=r"Y:\\proj\\season01\\ep105\\",
            rule_types={'season': 'number', 'episode': 'number'},
        )
        # → {'season': 1, 'episode': 5}
    """
    return _extract_from_rule(rule, path_string, rule_types)

PathResolver.extract = _path_resolver_extract