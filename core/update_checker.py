# ddl_scene_finder/core/update_checker.py
"""
GitHub Releases 에서 최신 버전을 확인합니다. (확인만 합니다. 다운로드 / 설치는 하지 않음)
Qt 의존성 없음. 순수 파이썬 (urllib).

    result = check_for_update("0.1.0")
    if result.update_available:
        print(result.latest_version, result.page_url)

- 최신 릴리스: GET https://api.github.com/repos/<저장소>/releases/latest
  (draft / prerelease 는 GitHub 가 제외합니다.)
- 태그 'v1.2.3' 과 앱 버전 '1.2.3' 을 숫자 단위로 비교합니다. ('1.10.0' > '1.9.0')
- 네트워크 오류 / 릴리스 없음은 UpdateCheckError 로 알립니다. 호출 쪽(UI)은 스레드에서 부릅니다.
- 인증 없이 요청하므로 저장소가 공개여야 합니다 (비공개 저장소는 404 → 확인 불가로 표시).
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Tuple

GITHUB_REPOSITORY = "d-dlzndi/ddl_scene_finder"
GITHUB_URL = f"https://github.com/{GITHUB_REPOSITORY}"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPOSITORY}/releases"
_LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
_TIMEOUT_SECONDS = 10


class UpdateCheckError(Exception):
    """최신 버전을 확인하지 못함 (네트워크 오류, 릴리스 없음, 응답 형식 오류)."""


@dataclass(frozen=True)
class UpdateCheckResult:
    current_version: str
    latest_version: str
    page_url: str          # 최신 릴리스 페이지
    release_notes: str = ""

    @property
    def update_available(self) -> bool:
        return parse_version(self.latest_version) > parse_version(self.current_version)


def parse_version(text: str) -> Tuple[int, ...]:
    """'v1.2.3' / '1.2' / '1.2.3-beta' → (1, 2, 3) / (1, 2, 0) / (1, 2, 3). 숫자가 없으면 (0,)."""
    numbers = [int(n) for n in re.findall(r"\d+", text.strip().lstrip("vV").split("-")[0])]
    while len(numbers) < 3:
        numbers.append(0)
    return tuple(numbers)


def fetch_latest_release() -> dict:
    """GitHub API 로 최신 릴리스 JSON 을 가져옵니다."""
    request = urllib.request.Request(
        _LATEST_RELEASE_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "ddl_scene_finder"},
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            # 비공개 저장소도 인증 없이는 404 로 응답합니다.
            raise UpdateCheckError(
                "게시된 릴리스가 없거나, 저장소가 비공개라 확인할 수 없습니다.\n"
                f"직접 확인: {RELEASES_PAGE_URL}"
            ) from None
        raise UpdateCheckError(f"GitHub 응답 오류 (HTTP {e.code})") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        reason = getattr(e, "reason", e)
        raise UpdateCheckError(f"GitHub 에 연결할 수 없습니다: {reason}") from None
    except ValueError:
        raise UpdateCheckError("GitHub 응답을 읽을 수 없습니다.") from None


def check_for_update(current_version: str) -> UpdateCheckResult:
    """최신 릴리스와 현재 버전을 비교합니다. 실패하면 UpdateCheckError."""
    release = fetch_latest_release()
    tag = str(release.get("tag_name") or "").strip()
    if not tag:
        raise UpdateCheckError("릴리스에 버전 태그가 없습니다.")
    return UpdateCheckResult(
        current_version=current_version,
        latest_version=tag.lstrip("vV"),
        page_url=str(release.get("html_url") or RELEASES_PAGE_URL),
        release_notes=str(release.get("body") or "").strip(),
    )
