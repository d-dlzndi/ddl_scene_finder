# ddl_scene_finder/core/project_note.py
r"""
프로젝트 메모: 프로젝트 ini 의 [SETTING] note.
Qt 의존성 없음. 순수 파이썬.

저장 형식 (한 줄)
    [SETTING]
    note = 첫 줄\n둘째 줄 \; 세미콜론도 가능

    \n = 줄바꿈, \; = ';', \\ = '\'
    ini 파서가 ' ;' 뒤를 주석으로 잘라내므로(inline_comment_prefixes) ';' 는 이스케이프합니다.
    직접 여러 줄(들여쓴 이어지는 줄)로 적어도 읽을 수 있습니다.

쓰기는 ini 전체를 configparser 로 다시 쓰지 않고 note 줄만 바꿉니다.
(다시 쓰면 사용자가 적어 둔 주석이 사라지므로) 메모가 비면 note 줄을 지웁니다.
"""

from __future__ import annotations

import re
from typing import List, Optional

NOTE_KEY = "note"
_SECTION_SETTING = "SETTING"

_ESCAPES = {"\\": "\\\\", "\n": "\\n", ";": "\\;"}
_UNESCAPE_PATTERN = re.compile(r"\\([\\n;])")
_SECTION_HEADER = re.compile(r"^\s*\[(?P<name>[^\]]+)\]")
_NOTE_LINE = re.compile(rf"^{NOTE_KEY}\s*[=:]", re.IGNORECASE)


def escape_note(note: str) -> str:
    text = note.replace("\r\n", "\n").replace("\r", "\n").strip()
    return "".join(_ESCAPES.get(ch, ch) for ch in text)


def unescape_note(raw: str) -> str:
    return _UNESCAPE_PATTERN.sub(lambda m: "\n" if m.group(1) == "n" else m.group(1), raw).strip()


def _find_setting_section(lines: List[str]) -> Optional[tuple]:
    """[SETTING] 섹션의 (헤더 줄 번호, 끝 줄 번호(다음 섹션 헤더 또는 파일 끝)). 없으면 None."""
    start = None
    for index, line in enumerate(lines):
        match = _SECTION_HEADER.match(line)
        if not match:
            continue
        if start is not None:
            return start, index
        if match.group("name").strip() == _SECTION_SETTING:
            start = index
    return (start, len(lines)) if start is not None else None


def _replace_note_lines(lines: List[str], note_line: Optional[str]) -> List[str]:
    section = _find_setting_section(lines)
    if section is None:
        return ([f"[{_SECTION_SETTING}]", note_line, ""] + lines) if note_line else lines

    start, end = section
    for index in range(start + 1, end):
        if not _NOTE_LINE.match(lines[index]):
            continue
        # 기존 note 와 들여쓴 이어지는 줄(직접 여러 줄로 적은 경우)을 바꿉니다.
        stop = index + 1
        while stop < end and lines[stop][:1] in (" ", "\t") and lines[stop].strip():
            stop += 1
        return lines[:index] + ([note_line] if note_line else []) + lines[stop:]

    if not note_line:
        return lines
    insert_at = end
    while insert_at > start + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1  # 섹션 끝 빈 줄 앞에 넣음
    return lines[:insert_at] + [note_line] + lines[insert_at:]


def save_project_note(ini_path: str, note: str) -> None:
    """ini 의 [SETTING] note 만 바꿔 저장합니다. 인코딩(UTF-8, BOM 여부)과 줄바꿈 형식은 유지합니다."""
    with open(ini_path, "rb") as f:
        data = f.read()
    has_bom = data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in text else "\n"

    escaped = escape_note(note)
    lines = _replace_note_lines(text.splitlines(), f"{NOTE_KEY} = {escaped}" if escaped else None)

    output = newline.join(lines) + newline
    with open(ini_path, "wb") as f:
        f.write((b"\xef\xbb\xbf" if has_bom else b"") + output.encode("utf-8"))
