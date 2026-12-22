# ddl_scene_finder/release_notes.py
"""
릴리스 노트(변경 이력) 생성. GitHub Actions 릴리스가 이 출력을 릴리스 본문으로 씁니다.

    python release_notes.py --tag v0.2.1 > notes.md      # 이번 태그 + 이전 모든 버전
    python release_notes.py                              # 태그 전(HEAD) 미리보기

- 버전 = 'v*' 태그. 각 버전의 항목 = 이전 태그 다음부터 그 태그까지의 커밋 제목 (merge 제외).
- 버전만 올린 커밋(제목이 'v1.2.3' 형태)은 뺍니다.
- 이번 버전을 맨 위에, 그 아래에 이전 버전 전체를 최신순으로 붙여 한 페이지에서 모든 이력을 봅니다.
  앱의 업데이트 확인 창(자세히 보기)에도 이 본문이 그대로 나옵니다.
- --tag 의 태그가 아직 없으면 HEAD 를 그 버전으로 보고 만듭니다 (로컬 미리보기용).
- 커밋 제목을 그대로 쓰므로 커밋 메시지 첫 줄을 변경 내용 요약으로 쓰면 됩니다. 별도로 고칠 파일은 없습니다.
CI 는 태그 전체가 필요하므로 checkout 에 fetch-depth: 0 을 줍니다.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from typing import List, Optional, Tuple

_VERSION_ONLY_SUBJECT = re.compile(r"^v?\d+(\.\d+)*$")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", check=True).stdout


def tag_exists(tag: str) -> bool:
    return subprocess.run(["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag}"],
                          capture_output=True).returncode == 0


def version_tags() -> List[str]:
    """'v*' 태그, 오래된 버전부터."""
    return [t for t in git("tag", "--list", "v*", "--sort=v:refname").split() if t]


def commit_subjects(revision_range: str) -> List[str]:
    subjects = git("log", "--no-merges", "--format=%s", revision_range).splitlines()
    return [s.strip() for s in subjects if s.strip() and not _VERSION_ONLY_SUBJECT.match(s.strip())]


def ref_date(ref: str) -> str:
    return git("log", "-1", "--format=%cs", ref).strip()


def releases(current_tag: Optional[str]) -> List[Tuple[str, str, List[str]]]:
    """[(버전, 날짜, 커밋 제목들)] 최신순. current_tag 가 태그로 없으면 HEAD 를 그 버전으로 추가."""
    tags = version_tags()
    refs = [(tag, tag) for tag in tags]
    if current_tag and current_tag not in tags:
        refs.append((current_tag, "HEAD"))
    if current_tag:
        # 이번 태그보다 뒤의 태그는 제외 (예전 태그로 다시 빌드할 때)
        names = [name for name, _ in refs]
        refs = refs[: names.index(current_tag) + 1]

    result = []
    previous_ref = None
    for name, ref in refs:
        revision_range = f"{previous_ref}..{ref}" if previous_ref else ref
        result.append((name, ref_date(ref), commit_subjects(revision_range)))
        previous_ref = ref
    return list(reversed(result))


def render(current_tag: Optional[str]) -> str:
    lines: List[str] = []
    for index, (name, date, subjects) in enumerate(releases(current_tag)):
        if index == 1:
            lines += ["---", "", "## 이전 버전", ""]
        heading = "##" if index == 0 else "###"
        lines.append(f"{heading} {name} ({date})")
        lines += [f"- {subject}" for subject in subjects] or ["- (변경 내용 없음)"]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="태그별 커밋 제목으로 릴리스 노트 생성")
    parser.add_argument("--tag", help="이번 릴리스 태그 (예: v0.2.1). 생략하면 HEAD 미리보기")
    parser.add_argument("--output", help="저장할 파일 (생략하면 stdout)")
    args = parser.parse_args()
    current = args.tag
    if current and not tag_exists(current):
        print(f"[release_notes] 태그 {current} 가 없어 HEAD 로 만듭니다.", file=sys.stderr)
    text = render(current or "Unreleased")
    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
