# ddl_scene_finder/core/dcc_registry.py
"""
인식할 DCC 프로그램 목록 (config/dcc.ini) 과 창 제목에서 씬 파일 경로를 찾는 규칙.
Qt 의존성 없음. 순수 파이썬.

    [Houdini]
    enabled    = yes                        ; no 면 무시 (생략 시 yes)
    process    = houdini*.exe, happrentice.exe
                                            ; 실행 파일 이름 패턴 (쉼표 구분, 대소문자 무시, * ? 사용 가능)
                                            ; 버전마다 설치 경로가 달라도 exe 이름은 같으므로 한 번만 적으면 됩니다.
    extensions = hip, hipnc, hiplc          ; 씬 파일 확장자. 제목에서 이 확장자로 끝나는 절대 경로를 찾습니다.
    title      = <정규식>                   ; (선택) 제목 형식이 특이할 때. (?P<path>...) 그룹이 경로.

제목에 절대 경로가 없으면 (untitled.hip 처럼 저장 안 된 씬) 경로 없음으로 봅니다.
"""

from __future__ import annotations

import configparser
import fnmatch
import os
import re
from dataclasses import dataclass, field
from typing import List, Optional, Pattern, Tuple

from core.app_settings import DEFAULT_DCC_REGISTRY_PATH

# 드라이브(C:\ C:/), UNC(\\server), 유닉스(/) 로 시작해 확장자로 끝나는 경로.
# 제목 앞뒤의 수정 표시(*), 대괄호, " - 프로그램 이름" 등은 경로에 포함되지 않습니다.
_PATH_TEMPLATE = r'(?P<path>(?:[A-Za-z]:[\\/]|\\\\|/)[^<>"|?*\r\n]*?\.(?:{exts}))(?![\w.])'


@dataclass
class DccProgram:
    name: str
    process_patterns: Tuple[str, ...]
    title_pattern: Pattern[str]
    enabled: bool = True

    def matches_process(self, exe_name: str) -> bool:
        exe_name = exe_name.lower()
        return any(fnmatch.fnmatchcase(exe_name, pattern) for pattern in self.process_patterns)

    def scene_path_from_title(self, title: str) -> str:
        """창 제목에서 씬 파일 절대 경로를 찾습니다. 없으면 빈 문자열."""
        match = self.title_pattern.search(title)
        if not match:
            return ""
        path = match.group("path").strip()
        return path if _is_absolute(path) else ""


@dataclass
class DccRegistry:
    programs: List[DccProgram] = field(default_factory=list)
    source_path: str = ""

    def find(self, exe_name: str) -> Optional[DccProgram]:
        """exe 이름에 해당하는 (사용 중인) DCC. 없으면 None."""
        if not exe_name:
            return None
        for program in self.programs:
            if program.enabled and program.matches_process(exe_name):
                return program
        return None


def _is_absolute(path: str) -> bool:
    return bool(re.match(r"^(?:[A-Za-z]:[\\/]|\\\\|/)", path))


def _split_list(raw: str) -> List[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def build_title_pattern(extensions: List[str], custom: str = "") -> Pattern[str]:
    if custom:
        pattern = re.compile(custom, re.IGNORECASE)
        if "path" not in pattern.groupindex:
            raise ValueError(f"title 정규식에 (?P<path>...) 그룹이 없습니다: {custom}")
        return pattern
    if not extensions:
        raise ValueError("extensions 또는 title 이 필요합니다.")
    exts = "|".join(re.escape(ext.lstrip(".")) for ext in extensions)
    return re.compile(_PATH_TEMPLATE.format(exts=exts), re.IGNORECASE)


def load_dcc_registry(path: str = DEFAULT_DCC_REGISTRY_PATH) -> DccRegistry:
    """
    dcc.ini 를 읽습니다. 파일이 없으면 빈 목록.
    잘못된 섹션은 건너뛰고 경고만 출력합니다 (나머지 프로그램은 계속 인식).
    """
    registry = DccRegistry(source_path=path)
    if not os.path.isfile(path):
        return registry

    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read(path, encoding="utf-8")

    for name in parser.sections():
        section = parser[name]
        try:
            patterns = tuple(p.lower() for p in _split_list(section.get("process", "")))
            if not patterns:
                raise ValueError("process 가 비어 있습니다.")
            registry.programs.append(DccProgram(
                name=name,
                process_patterns=patterns,
                title_pattern=build_title_pattern(
                    _split_list(section.get("extensions", "")),
                    section.get("title", "").strip(),
                ),
                enabled=section.getboolean("enabled", fallback=True),
            ))
        except (ValueError, re.error) as e:
            print(f"[ddl_scene_finder] dcc.ini [{name}] 무시: {e}")
    return registry
