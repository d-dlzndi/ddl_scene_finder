# ddl_scene_finder/core/update_checker.py
"""
GitHub Releases 에서 최신 버전을 확인합니다. (다운로드 / 설치는 core.update_installer)
Qt 의존성 없음. 순수 파이썬 (urllib).

    result = check_for_update("0.1.0")
    if result.update_available:
        print(result.latest_version, result.page_url)

- 최신 릴리스: GET https://api.github.com/repos/<저장소>/releases/latest
  (draft / prerelease 는 GitHub 가 제외합니다.)
- 태그 'v1.2.3' 과 앱 버전 '1.2.3' 을 숫자 단위로 비교합니다. ('1.10.0' > '1.9.0')
- 네트워크 오류 / 릴리스 없음은 UpdateCheckError 로 알립니다. 호출 쪽(UI)은 스레드에서 부릅니다.
- 인증 없이 요청하므로 저장소가 공개여야 합니다 (비공개 저장소는 404 → 확인 불가로 표시).
- 릴리스 첨부 파일 중 배포 zip(ddl_scene_finder-<버전>.zip)과 체크섬 파일(<zip>.sha256)을 찾아
  결과에 담습니다. 자동 설치는 이 둘을 씁니다.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Optional, Tuple

GITHUB_REPOSITORY = "d-dlzndi/ddl_scene_finder"
GITHUB_URL = f"https://github.com/{GITHUB_REPOSITORY}"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPOSITORY}/releases"
_LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
_TIMEOUT_SECONDS = 10
USER_AGENT = "ddl_scene_finder"

PACKAGE_NAME_PATTERN = re.compile(r"^ddl_scene_finder-[^/\\]+\.zip$")  # 배포 zip
CHECKSUM_SUFFIX = ".sha256"  # 배포 zip 의 SHA-256 체크섬 파일 = <zip 이름>.sha256


class UpdateCheckError(Exception):
    """최신 버전을 확인하지 못함 (네트워크 오류, 릴리스 없음, 응답 형식 오류)."""


@dataclass(frozen=True)
class ReleaseAsset:
    """릴리스 첨부 파일."""
    name: str
    url: str          # browser_download_url
    size: int = 0
    digest: str = ""  # GitHub 가 계산한 해시 ("sha256:<hex>"). 오래된 릴리스는 없을 수 있음


@dataclass(frozen=True)
class UpdateCheckResult:
    current_version: str
    latest_version: str
    page_url: str          # 최신 릴리스 페이지
    release_notes: str = ""
    package: Optional[ReleaseAsset] = None        # 배포 zip (없으면 자동 설치 불가)
    checksum_file: Optional[ReleaseAsset] = None  # <zip>.sha256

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
        headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT},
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


def _parse_assets(release: dict) -> Tuple[Optional[ReleaseAsset], Optional[ReleaseAsset]]:
    """릴리스 JSON 의 assets 에서 (배포 zip, 체크섬 파일)을 찾습니다."""
    assets = {}
    for item in release.get("assets") or []:
        name = str(item.get("name") or "")
        url = str(item.get("browser_download_url") or "")
        if name and url:
            assets[name] = ReleaseAsset(name, url, int(item.get("size") or 0), str(item.get("digest") or ""))
    package = next((a for n, a in sorted(assets.items()) if PACKAGE_NAME_PATTERN.match(n)), None)
    checksum = assets.get(package.name + CHECKSUM_SUFFIX) if package else None
    return package, checksum


def check_for_update(current_version: str) -> UpdateCheckResult:
    """최신 릴리스와 현재 버전을 비교합니다. 실패하면 UpdateCheckError."""
    release = fetch_latest_release()
    tag = str(release.get("tag_name") or "").strip()
    if not tag:
        raise UpdateCheckError("릴리스에 버전 태그가 없습니다.")
    package, checksum_file = _parse_assets(release)
    return UpdateCheckResult(
        current_version=current_version,
        latest_version=tag.lstrip("vV"),
        page_url=str(release.get("html_url") or RELEASES_PAGE_URL),
        release_notes=str(release.get("body") or "").strip(),
        package=package,
        checksum_file=checksum_file,
    )
