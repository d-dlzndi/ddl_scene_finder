# ddl_scene_finder/core/dcc_registry.py
"""
인식할 DCC 프로그램 목록 (config/dcc.ini) 과 창 제목에서 씬 파일 경로를 찾는 규칙.
Qt 의존성 없음. 순수 파이썬.

    [Houdini]
    enabled    = yes                        ; no 면 무시 (생략 시 yes)
    process    = houdini*.exe, happrentice.exe
                                            ; 실행 파일 이름 패턴 (쉼표 구분, 대소문자 무시, * ? 사용 가능)
                                            ; 버전마다 설치 경로가 달라도 exe 이름은 같으므로 한 번만 적으면 됩니다.
    extensions = hip, hipnc, hiplc          ; 씬 파일 확장자
    title      = <정규식>                   ; (선택) 제목 형식이 특이할 때. (?P<path>...) 그룹이 경로.

제목에서 씬 파일을 찾는 순서
  1차: 확장자로 끝나는 절대 경로        "*Y:/proj/scene.hip - Houdini FX 21.0"  → Y:/proj/scene.hip
  2차: 경로가 없으면 확장자로 끝나는 파일 이름 (이름 안의 공백 허용)
                                        "Fusion Studio - [test.comp]"           → test.comp
                                        "my scene v2.hip - Houdini FX"          → my scene v2.hip
       파일 이름은 제목 맨 앞, [ ( " * 뒤, " - " 뒤, ": " 뒤에서 시작하는 것만 찾습니다.
  절대 경로는 폴더 / 파일 이름에 공백이 있어도 됩니다 ("Y:/my proj/sc 010/a b.hip").
       (파일 이름만으로는 프로젝트의 파일명 rule 로만 씬넘버를 추측할 수 있습니다.)
  untitled 로 시작하는 이름(저장 안 된 씬)은 무시합니다.
"""

from __future__ import annotations

import configparser
import fnmatch
import os
import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Pattern, Tuple

from core.app_settings import DEFAULT_DCC_REGISTRY_PATH

# 드라이브(C:\ C:/), UNC(\\server), 유닉스(/) 로 시작해 확장자로 끝나는 경로.
# 제목 앞뒤의 수정 표시(*), 대괄호, " - 프로그램 이름" 등은 경로에 포함되지 않습니다.
_PATH_TEMPLATE = r'(?P<path>(?:[A-Za-z]:[\\/]|\\\\|/)[^<>"|?*\r\n]*?\.(?:{exts}))(?![\w.])'
# 파일 이름 (공백 포함 가능). 제목의 구획이 시작되는 곳에서만 시작합니다:
#   제목 맨 앞 / 대괄호·괄호·따옴표·수정 표시(*) 뒤 / " - " 뒤 / ": " 뒤
# 이름 안에는 경로 문자(\ / :), 대괄호·괄호, " - " 구분자가 들어가지 않습니다.
#   "my scene v2.hip - Houdini FX"   → my scene v2.hip
#   "Fusion Studio - [my test.comp]" → my test.comp
#   "Houdini - my scene.hip"         → my scene.hip   ("Houdini - my scene.hip" 전체가 아님)
_NAME_TEMPLATE = (
    r'''(?:^|(?<=[\[("'*])|(?<=\s-\s)|(?<=:\s))'''
    r'''(?P<path>(?=[^\s])(?:(?!\s-\s)[^\\/:*?"<>|\[\]()\r\n])+?\.(?:{exts}))(?![\w.])'''
)

_UNSAVED_PREFIX = "untitled"

_FILE_HEADER = """\
; ddl_scene_finder - 창 제목으로 현재 씬 파일을 읽을 DCC 프로그램 목록
; (툴의 'DCC 프로그램 목록' 창에서 편집할 수 있습니다. 직접 고쳐도 됩니다.)
;
; [표시 이름]
; enabled    = yes | no                 생략 시 yes
; process    = 실행 파일 이름 패턴        쉼표 구분, 대소문자 무시, * ? 사용 가능
; extensions = 씬 파일 확장자            제목에서 이 확장자로 끝나는 절대 경로, 없으면 파일 이름을 찾음
; title      = 정규식 (선택)             제목 형식이 특이할 때만. (?P<path>...) 그룹이 경로
;
; 제목 예시
;   Houdini      : *Y:/proj/scene.hip - Houdini FX 21.0.440
;   Maya         : Autodesk Maya 2024: D:/proj/scene.mb*
;   Nuke         : Nuke 15.0v4 - D:/proj/comp.nk
;   Blender      : Blender* [D:\\proj\\scene.blend]
;   Fusion Studio: Fusion Studio - [test.comp]   (파일 이름만 표시됨)

"""


def _join_exts(extensions: Iterable[str]) -> str:
    return "|".join(re.escape(ext) for ext in extensions)


def _is_absolute(path: str) -> bool:
    return bool(re.match(r"^(?:[A-Za-z]:[\\/]|\\\\|/)", path))


def _is_bare_name(path: str) -> bool:
    return bool(path) and not re.search(r"[\\/:]", path)


def _is_unsaved(path: str) -> bool:
    return os.path.basename(path.replace("\\", "/")).lower().startswith(_UNSAVED_PREFIX)


def split_list(raw: str) -> Tuple[str, ...]:
    """'a, b,c' → ('a', 'b', 'c')"""
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass
class DccProgram:
    """
    DCC 하나. 만들 때 패턴을 검사하므로 잘못된 값이면 ValueError 가 납니다.

    Attributes:
        processes:   exe 이름 패턴 (소문자로 비교)
        extensions:  씬 파일 확장자 ('.' 없이)
        title_regex: (선택) 사용자 정규식. (?P<path>...) 그룹 필요
    """
    name: str
    processes: Tuple[str, ...]
    extensions: Tuple[str, ...] = ()
    title_regex: str = ""
    enabled: bool = True
    _path_pattern: Optional[Pattern[str]] = field(default=None, init=False, repr=False, compare=False)
    _name_pattern: Optional[Pattern[str]] = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self):
        self.name = self.name.strip()
        self.processes = tuple(p.strip().lower() for p in self.processes if p.strip())
        self.extensions = tuple(e.strip().lstrip(".").lower() for e in self.extensions if e.strip())
        self.title_regex = self.title_regex.strip()
        if not self.name:
            raise ValueError("이름이 비어 있습니다.")
        if not self.processes:
            raise ValueError("실행 파일 패턴이 비어 있습니다.")

        if self.title_regex:
            try:
                self._path_pattern = re.compile(self.title_regex, re.IGNORECASE)
            except re.error as e:
                raise ValueError(f"제목 정규식 오류: {e}") from None
            if "path" not in self._path_pattern.groupindex:
                raise ValueError("제목 정규식에 (?P<path>...) 그룹이 없습니다.")
        elif not self.extensions:
            raise ValueError("확장자 또는 제목 정규식이 필요합니다.")

        if self.extensions:
            exts = _join_exts(self.extensions)
            if self._path_pattern is None:
                self._path_pattern = re.compile(_PATH_TEMPLATE.format(exts=exts), re.IGNORECASE)
            self._name_pattern = re.compile(_NAME_TEMPLATE.format(exts=exts), re.IGNORECASE)

    def matches_process(self, exe_name: str) -> bool:
        exe_name = exe_name.lower()
        return any(fnmatch.fnmatchcase(exe_name, pattern) for pattern in self.processes)

    def scene_path_from_title(self, title: str) -> str:
        """
        창 제목에서 씬 파일 경로를 찾습니다. 절대 경로가 없으면 파일 이름.
        둘 다 없거나 저장 안 된 씬(untitled)이면 빈 문자열.
        """
        match = self._path_pattern.search(title)
        if match:
            path = match.group("path").strip()
            if (_is_absolute(path) or _is_bare_name(path)) and not _is_unsaved(path):
                return path
        if self._name_pattern is not None:
            for match in self._name_pattern.finditer(title):
                name = match.group("path")
                if not _is_unsaved(name):
                    return name
        return ""


@dataclass
class DccRegistry:
    programs: List[DccProgram] = field(default_factory=list)
    source_path: str = ""

    def find(self, exe_name: str) -> Optional[DccProgram]:
        """exe 이름에 해당하는 (사용 중인) DCC. 없으면 None. 목록 위쪽이 우선합니다."""
        if not exe_name:
            return None
        for program in self.programs:
            if program.enabled and program.matches_process(exe_name):
                return program
        return None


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
            registry.programs.append(DccProgram(
                name=name,
                processes=split_list(section.get("process", "")),
                extensions=split_list(section.get("extensions", "")),
                title_regex=section.get("title", ""),
                enabled=section.getboolean("enabled", fallback=True),
            ))
        except ValueError as e:
            print(f"[ddl_scene_finder] dcc.ini [{name}] 무시: {e}")
    return registry


def save_dcc_registry(programs: Iterable[DccProgram], path: str = DEFAULT_DCC_REGISTRY_PATH) -> None:
    """목록을 dcc.ini 로 저장합니다. (설명 주석은 다시 씁니다)"""
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    for program in programs:
        section = {
            "enabled": "yes" if program.enabled else "no",
            "process": ", ".join(program.processes),
            "extensions": ", ".join(program.extensions),
        }
        if program.title_regex:
            section["title"] = program.title_regex
        parser[program.name] = section

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(_FILE_HEADER)
        parser.write(f)
