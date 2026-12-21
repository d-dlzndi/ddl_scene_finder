# ddl_scene_finder/core/project_document.py
"""
프로젝트 ini 를 "편집용" 모델로 읽고 쓰기. (프로젝트 편집 창이 사용)
Qt 의존성 없음. 순수 파이썬.

ini_parser.ProjectConfig 는 툴 동작용 (해석된 값) 이고, 이 모듈의 ProjectDocument 는
ini 에 적힌 그대로를 편집하고 다시 저장하기 위한 모델입니다.

  ProjectDocument
  ├── title / auto_copy / extra_settings      [SETTING] (category 는 paths 의 순서·사용 여부로 만듦)
  ├── fields: list[FieldDef]                  [RULE]    (순서 유지)
  ├── paths:  list[PathSectionDef]            PATH 섹션 (목록 순서 = category 순서, enabled=False 면 category 에서 빠짐)
  └── extra_sections                          그 밖의 섹션 (편집하지 않고 그대로 보존)

저장 시 주의
  - configparser 로 다시 쓰므로 ini 의 주석은 사라집니다. (사용자 동의 사항)
  - 모르는 키 / 섹션은 그대로 보존합니다.
"""

from __future__ import annotations

import copy
import io
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from core.ini_parser import (
    FIELD_TYPE_NUMBER,
    FIELD_TYPE_STRING,
    _new_config_parser,
    is_rule_key,
    split_field_spec,
)
from core.path_resolver import TOKEN_PATTERN

SECTION_SETTING = "SETTING"
SECTION_RULE = "RULE"
_RESERVED_SECTIONS = (SECTION_SETTING, SECTION_RULE)

KEY_TITLE = "default_title"
KEY_AUTO_COPY = "default_auto_copy_file_path"
KEY_CATEGORY = "category"
KEY_CREATE_FOLDER = "create_folder_button"

FIELD_TYPES = (FIELD_TYPE_NUMBER, FIELD_TYPE_STRING)
DEFAULT_KIND_NONE = "none"        # number          → 0 / 빈 값
DEFAULT_KIND_DEFAULT = "default"  # number (101)    → 수정 가능한 기본값
DEFAULT_KIND_FIXED = "fixed"      # number "101"    → 고정값
DEFAULT_KINDS = (DEFAULT_KIND_NONE, DEFAULT_KIND_DEFAULT, DEFAULT_KIND_FIXED)

PROJECT_EXTENSION = ".ini"

# path_resolver.TOKEN_PATTERN 의 이름 규칙과 같아야 rule 에서 참조할 수 있습니다.
_FIELD_NAME_PATTERN = re.compile(r"[A-Za-z_]+")
_RULE_KEY_PATTERN = re.compile(r"rule\w*")
_SECTION_KEY_PATTERN = re.compile(r"[A-Za-z0-9_\-]+")
_INVALID_FILE_CHARS = set('<>:"/\\|?*')


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


def _parse_bool(value: Optional[str]) -> Optional[bool]:
    if value is None or not value.strip():
        return None
    return value.strip().lower() in ("yes", "true", "1", "on")


# ──────────────────────────────────────────────
# 모델
# ──────────────────────────────────────────────

@dataclass
class FieldDef:
    """[RULE] 의 한 줄. kind 가 none 이면 value 는 무시됩니다."""
    name: str
    type: str = FIELD_TYPE_NUMBER
    kind: str = DEFAULT_KIND_NONE
    value: str = ""

    @classmethod
    def from_raw(cls, name: str, raw: str) -> "FieldDef":
        parts = split_field_spec(raw)
        if parts is None:
            return cls(name, FIELD_TYPE_STRING)
        ftype, default, fixed = parts
        ftype = FIELD_TYPE_NUMBER if ftype.lower() == FIELD_TYPE_NUMBER else FIELD_TYPE_STRING
        if fixed is not None:
            return cls(name, ftype, DEFAULT_KIND_FIXED, fixed)
        if default is not None:
            return cls(name, ftype, DEFAULT_KIND_DEFAULT, default.strip())
        return cls(name, ftype)

    def to_raw(self) -> str:
        if self.kind == DEFAULT_KIND_FIXED:
            return f'{self.type} "{self.value}"'
        if self.kind == DEFAULT_KIND_DEFAULT:
            return f"{self.type} ({self.value})"
        return self.type


@dataclass
class PathSectionDef:
    """PATH 섹션 하나. rules 는 (키, rule) 순서 목록."""
    key: str
    title: str = ""
    enabled: bool = True
    create_folder: bool = False
    rules: List[Tuple[str, str]] = field(default_factory=list)
    extra_options: Dict[str, str] = field(default_factory=dict)


@dataclass
class ProjectDocument:
    title: str = ""
    auto_copy: Optional[bool] = None  # None = 전역 설정 따름
    extra_settings: Dict[str, str] = field(default_factory=dict)
    fields: List[FieldDef] = field(default_factory=list)
    paths: List[PathSectionDef] = field(default_factory=list)
    extra_sections: Dict[str, Dict[str, str]] = field(default_factory=dict)

    def copy(self) -> "ProjectDocument":
        return copy.deepcopy(self)

    def validate(self) -> Tuple[List[str], List[str]]:
        """(저장할 수 없는 오류, 저장은 되지만 확인이 필요한 경고)."""
        errors: List[str] = []
        warnings: List[str] = []

        field_names = set()
        for index, fdef in enumerate(self.fields, start=1):
            where = f"필드 {index}행"
            if not _FIELD_NAME_PATTERN.fullmatch(fdef.name):
                errors.append(f"{where}: 이름 '{fdef.name}' 은(는) 영문자와 _ 만 쓸 수 있습니다.")
            elif fdef.name in field_names:
                errors.append(f"{where}: 이름 '{fdef.name}' 이(가) 중복됩니다.")
            field_names.add(fdef.name)
            if fdef.type not in FIELD_TYPES or fdef.kind not in DEFAULT_KINDS:
                errors.append(f"{where}: 타입 / 기본값 종류가 잘못되었습니다.")
            elif fdef.kind != DEFAULT_KIND_NONE:
                if fdef.type == FIELD_TYPE_NUMBER and not fdef.value.strip().isdigit():
                    errors.append(f"{where}: '{fdef.name}' 의 기본값은 0 이상의 숫자여야 합니다.")
                if fdef.kind == DEFAULT_KIND_FIXED and '"' in fdef.value:
                    errors.append(f"{where}: 고정값에는 \" 를 쓸 수 없습니다.")
                if fdef.kind == DEFAULT_KIND_DEFAULT and ")" in fdef.value:
                    errors.append(f"{where}: 기본값에는 ) 를 쓸 수 없습니다.")

        section_keys = set()
        for pdef in self.paths:
            label = pdef.title or pdef.key or "(이름 없음)"
            if not _SECTION_KEY_PATTERN.fullmatch(pdef.key or ""):
                errors.append(f"경로 섹션 '{label}': 섹션 키는 영문자 / 숫자 / _ / - 만 쓸 수 있습니다.")
            elif pdef.key.upper() in _RESERVED_SECTIONS or pdef.key.upper() in section_keys:
                errors.append(f"경로 섹션 '{label}': 섹션 키 '{pdef.key}' 이(가) 중복되거나 예약어입니다.")
            section_keys.add((pdef.key or "").upper())

            rule_keys = set()
            if not pdef.rules:
                warnings.append(f"경로 섹션 '{label}': rule 이 없습니다.")
            for rule_key, rule in pdef.rules:
                if not _RULE_KEY_PATTERN.fullmatch(rule_key):
                    errors.append(f"경로 섹션 '{label}': rule 키 '{rule_key}' 는 rule 로 시작해야 합니다 "
                                  "(영문자 / 숫자 / _).")
                elif rule_key in rule_keys:
                    errors.append(f"경로 섹션 '{label}': rule 키 '{rule_key}' 이(가) 중복됩니다.")
                rule_keys.add(rule_key)
                if not rule.strip():
                    errors.append(f"경로 섹션 '{label}': rule '{rule_key}' 이(가) 비어 있습니다.")
                unknown = sorted({
                    m.group("name") for m in TOKEN_PATTERN.finditer(rule)
                    if m.group("name") and m.group("name") not in field_names
                })
                if unknown:
                    warnings.append(f"경로 섹션 '{label}' / {rule_key}: 없는 필드 {', '.join(unknown)}")

        overlap = section_keys & {k.upper() for k in self.extra_sections}
        if overlap:
            errors.append(f"섹션 키가 다른 섹션과 겹칩니다: {', '.join(sorted(overlap))}")
        return errors, warnings


# ──────────────────────────────────────────────
# 읽기 / 쓰기
# ──────────────────────────────────────────────

def load_project_document(ini_path: str) -> ProjectDocument:
    """
    ini 를 편집용 모델로 읽습니다.
    category 에 있는 PATH 섹션은 그 순서로 enabled=True, 없지만 rule 이 있는 섹션은 뒤에 enabled=False 로 둡니다.
    """
    parser = _new_config_parser()
    with open(ini_path, encoding="utf-8") as f:
        parser.read_file(f)

    doc = ProjectDocument()
    settings = dict(parser[SECTION_SETTING]) if parser.has_section(SECTION_SETTING) else {}
    doc.title = settings.pop(KEY_TITLE, "")
    doc.auto_copy = _parse_bool(settings.pop(KEY_AUTO_COPY, None))
    category = [k.strip() for k in settings.pop(KEY_CATEGORY, "").split(",") if k.strip()]
    doc.extra_settings = settings

    if parser.has_section(SECTION_RULE):
        doc.fields = [FieldDef.from_raw(name, raw) for name, raw in parser[SECTION_RULE].items()]

    other_sections = [s for s in parser.sections() if s not in _RESERVED_SECTIONS]
    path_keys = [k for k in category if parser.has_section(k)]
    path_keys += [s for s in other_sections
                  if s not in path_keys and any(is_rule_key(k) for k in parser[s])]
    for key in path_keys:
        section = dict(parser[key])
        doc.paths.append(PathSectionDef(
            key=key,
            title=section.pop("title", ""),
            enabled=key in category,
            create_folder=bool(_parse_bool(section.pop(KEY_CREATE_FOLDER, None))),
            rules=[(k, v) for k, v in section.items() if is_rule_key(k)],
            extra_options={k: v for k, v in section.items() if not is_rule_key(k)},
        ))

    doc.extra_sections = {s: dict(parser[s]) for s in other_sections if s not in path_keys}
    return doc


def project_document_to_ini(doc: ProjectDocument) -> str:
    parser = _new_config_parser()

    settings: Dict[str, str] = {}
    if doc.title.strip():
        settings[KEY_TITLE] = doc.title.strip()
    if doc.auto_copy is not None:
        settings[KEY_AUTO_COPY] = _yes_no(doc.auto_copy)
    settings[KEY_CATEGORY] = ", ".join(p.key for p in doc.paths if p.enabled)
    settings.update(doc.extra_settings)
    parser[SECTION_SETTING] = settings

    parser[SECTION_RULE] = {f.name: f.to_raw() for f in doc.fields}

    for pdef in doc.paths:
        section: Dict[str, str] = {}
        if pdef.title.strip():
            section["title"] = pdef.title.strip()
        section.update({key: rule for key, rule in pdef.rules})
        section[KEY_CREATE_FOLDER] = _yes_no(pdef.create_folder)
        section.update(pdef.extra_options)
        parser[pdef.key] = section

    for name, values in doc.extra_sections.items():
        parser[name] = values

    buffer = io.StringIO()
    parser.write(buffer)
    return buffer.getvalue().rstrip() + "\n"


def save_project_document(doc: ProjectDocument, ini_path: str) -> None:
    """ini 로 저장합니다. 임시 파일에 쓴 뒤 바꿔치기하므로 쓰다 실패해도 기존 파일이 깨지지 않습니다."""
    text = project_document_to_ini(doc)
    os.makedirs(os.path.dirname(os.path.abspath(ini_path)), exist_ok=True)
    temp_path = ini_path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(temp_path, ini_path)


def new_project_document(title: str = "") -> ProjectDocument:
    """새 프로젝트 기본 틀."""
    return ProjectDocument(
        title=title,
        fields=[
            FieldDef("season"),
            FieldDef("episode"),
            FieldDef("scene"),
            FieldDef("shot"),
            FieldDef("frame_range_start", kind=DEFAULT_KIND_FIXED, value="1001"),
            FieldDef("frame_range_end", kind=DEFAULT_KIND_DEFAULT, value="1001"),
        ],
        paths=[PathSectionDef(
            key="PATH_WORK",
            title="작업",
            create_folder=True,
            rules=[("rule", r"D:\project\season{season:00}\ep{episode:00}\sc{scene:000}\{shot:0000}" "\\")],
        )],
    )


# ──────────────────────────────────────────────
# 프로젝트 파일
# ──────────────────────────────────────────────

def validate_project_name(name: str) -> Optional[str]:
    """파일 이름으로 쓸 수 있는 프로젝트 이름인지. 문제가 있으면 이유, 없으면 None."""
    if not name.strip():
        return "이름이 비어 있습니다."
    if name != name.strip() or name.endswith("."):
        return "이름 앞뒤에 공백이나 마침표를 둘 수 없습니다."
    if any(ch in _INVALID_FILE_CHARS or ord(ch) < 32 for ch in name):
        return '이름에 \\ / : * ? " < > | 를 쓸 수 없습니다.'
    return None


def project_path(directory: str, name: str) -> str:
    return os.path.join(directory, name + PROJECT_EXTENSION)


def project_name(ini_path: str) -> str:
    return os.path.splitext(os.path.basename(ini_path))[0]


def delete_project_file(ini_path: str) -> bool:
    """
    프로젝트 ini 를 삭제합니다. Windows 에서는 휴지통으로 보내므로 되살릴 수 있습니다.
    휴지통으로 보냈으면 True, 영구 삭제했으면 False. 실패하면 OSError.
    """
    if sys.platform == "win32" and _send_to_recycle_bin(ini_path):
        return True
    os.remove(ini_path)
    return False


def _send_to_recycle_bin(path: str) -> bool:
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_ushort),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    fo_delete = 3
    flags = 0x0040 | 0x0010 | 0x0004 | 0x0400  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
    operation = SHFILEOPSTRUCTW(
        wFunc=fo_delete, pFrom=os.path.abspath(path) + "\0", fFlags=flags,
    )
    try:
        result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    except (AttributeError, OSError):
        return False
    return result == 0 and not operation.fAnyOperationsAborted and not os.path.exists(path)
