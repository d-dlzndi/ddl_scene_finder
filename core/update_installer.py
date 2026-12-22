# ddl_scene_finder/core/update_installer.py
"""
자동 업데이트 (앱 쪽): 새 버전 zip 을 내려받아 검증하고 풀어 둔 뒤, 설치기(updater exe)를 실행합니다.
Qt 의존성 없음. UI(MainWindow)는 prepare_update 를 스레드에서 부르고, 끝나면 launch_updater 후 앱을 종료합니다.

    reason = install_blocker()                     # None 이면 이 실행본은 자동 설치 가능
    prepared = prepare_update(result, on_progress, is_cancelled)
    launch_updater(prepared)                       # 그 뒤 앱 종료 → 설치기가 교체 후 다시 실행

prepare_update 순서 (모두 %TEMP%/ddl_scene_finder_update/<버전>/ 안에서)
  1. 기대 체크섬: 릴리스의 <zip>.sha256 파일, 없으면 GitHub 가 계산한 asset digest. 둘 다 없으면 중단
  2. zip 다운로드 (진행률 / 취소)
  3. 내려받은 파일의 SHA-256 을 계산해 기대값과 비교. 다르면 파일을 지우고 중단
  4. 압축 해제 (zip 밖으로 나가는 경로는 거부) → 새 버전 폴더에 exe / _internal / 설치기가 있는지 확인

설치 위치: 지금 실행 중인 exe 폴더(APP_DIR)에 그대로 덮어씁니다. 교체 대상은 exe 와 _internal 뿐이고
config/ 등 다른 파일은 그대로 둡니다. 실제 교체는 앱이 종료된 뒤 설치기(updater/ddl_updater.py)가 합니다.
설치기는 앱 폴더가 아니라 풀어 둔 새 버전 안의 것을 실행하므로 설치기 자신도 함께 업데이트됩니다.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from typing import Callable, Optional

from core.app_settings import APP_DIR, IS_FROZEN
from core.update_checker import USER_AGENT, ReleaseAsset, UpdateCheckResult

APP_FOLDER_NAME = "ddl_scene_finder"                  # zip 안 최상위 폴더 이름
APP_EXE_NAME = "ddl_scene_finder.exe"
UPDATER_EXE_NAME = "ddl_scene_finder_updater.exe"
UPDATER_BUNDLE_DIR = "updater"                        # _internal/updater/<설치기>
UPDATE_WORK_ROOT = os.path.join(tempfile.gettempdir(), "ddl_scene_finder_update")

_TIMEOUT_SECONDS = 30
_CHUNK_SIZE = 256 * 1024
_SHA256_HEX = re.compile(r"\b([0-9a-fA-F]{64})\b")

# 진행 단계 (on_progress 의 첫 인자)
PHASE_CHECKSUM = "체크섬 정보 받는 중"
PHASE_DOWNLOAD = "다운로드 중"
PHASE_VERIFY = "체크섬 검사 중"
PHASE_EXTRACT = "압축 푸는 중"

ProgressCallback = Callable[[str, int, int], None]   # (단계, 진행량, 전체량. 전체를 모르면 0)


class UpdateInstallError(Exception):
    """자동 업데이트 준비 실패. 메시지는 사용자에게 그대로 보여 줍니다."""


class UpdateCancelled(UpdateInstallError):
    """사용자가 취소함."""


@dataclass(frozen=True)
class PreparedUpdate:
    version: str
    new_app_dir: str     # 풀어 둔 새 버전 (exe + _internal)
    updater_path: str    # 새 버전 안의 설치기
    log_path: str


# ──────────────────────────────────────────────
# 설치 가능 여부
# ──────────────────────────────────────────────

def install_blocker(app_dir: str = APP_DIR, frozen: bool = IS_FROZEN) -> Optional[str]:
    """자동 설치를 할 수 없는 이유. 가능하면 None."""
    if not frozen:
        return "개발 환경(python 실행)에서는 자동 설치를 하지 않습니다."
    if not os.path.isfile(os.path.join(app_dir, APP_EXE_NAME)):
        return f"설치 폴더에서 {APP_EXE_NAME} 를 찾을 수 없습니다: {app_dir}"
    try:
        with tempfile.NamedTemporaryFile(dir=app_dir, prefix=".write_test_"):
            pass
    except OSError:
        return f"설치 폴더에 쓸 권한이 없습니다: {app_dir}\n(사용자 폴더로 옮겨서 실행하세요)"
    return None


# ──────────────────────────────────────────────
# 다운로드 / 체크섬
# ──────────────────────────────────────────────

def _open_url(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        return urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS)
    except urllib.error.HTTPError as e:
        raise UpdateInstallError(f"다운로드 실패 (HTTP {e.code}): {url}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise UpdateInstallError(f"다운로드 실패: {getattr(e, 'reason', e)}") from None


def parse_sha256(text: str) -> str:
    """'<hex>  file.zip' / 'sha256:<hex>' 에서 64자리 16진수 해시를 꺼냅니다 (소문자). 없으면 ''."""
    match = _SHA256_HEX.search(text or "")
    return match.group(1).lower() if match else ""


def expected_sha256(result: UpdateCheckResult) -> str:
    """기대 체크섬: <zip>.sha256 파일 → 없으면 GitHub asset digest. 둘 다 없으면 UpdateInstallError."""
    if result.checksum_file is not None:
        with _open_url(result.checksum_file.url) as response:
            value = parse_sha256(response.read(4096).decode("utf-8", "replace"))
        if not value:
            raise UpdateInstallError(f"체크섬 파일을 읽을 수 없습니다: {result.checksum_file.name}")
        return value
    package = result.package
    if package is not None and package.digest.lower().startswith("sha256:"):
        value = parse_sha256(package.digest)
        if value:
            return value
    raise UpdateInstallError("릴리스에 체크섬 정보가 없어 안전하게 설치할 수 없습니다.\n릴리스 페이지에서 직접 받으세요.")


def download_file(asset: ReleaseAsset, dest_path: str, on_progress: ProgressCallback,
                  is_cancelled: Callable[[], bool]) -> None:
    with _open_url(asset.url) as response, open(dest_path, "wb") as f:
        total = int(response.headers.get("Content-Length") or asset.size or 0)
        done = 0
        while True:
            if is_cancelled():
                raise UpdateCancelled("업데이트를 취소했습니다.")
            chunk = response.read(_CHUNK_SIZE)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            on_progress(PHASE_DOWNLOAD, done, total)
    if total and done != total:
        raise UpdateInstallError(f"다운로드가 중간에 끊겼습니다 ({done} / {total} bytes).")


def sha256_of_file(path: str, on_progress: Optional[ProgressCallback] = None) -> str:
    digest = hashlib.sha256()
    total = os.path.getsize(path)
    done = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
            done += len(chunk)
            if on_progress:
                on_progress(PHASE_VERIFY, done, total)
    return digest.hexdigest()


# ──────────────────────────────────────────────
# 압축 해제 / 확인
# ──────────────────────────────────────────────

def extract_package(zip_path: str, dest_dir: str, on_progress: ProgressCallback,
                    is_cancelled: Callable[[], bool]) -> str:
    """zip 을 풀고 새 버전 폴더(dest/ddl_scene_finder)를 반환합니다. zip 밖으로 나가는 경로는 거부합니다."""
    dest_root = os.path.realpath(dest_dir)
    try:
        with zipfile.ZipFile(zip_path) as archive:
            members = archive.infolist()
            for index, member in enumerate(members, 1):
                target = os.path.realpath(os.path.join(dest_root, member.filename))
                if os.path.commonpath([dest_root, target]) != dest_root:
                    raise UpdateInstallError(f"zip 에 잘못된 경로가 있습니다: {member.filename}")
                if is_cancelled():
                    raise UpdateCancelled("업데이트를 취소했습니다.")
                archive.extract(member, dest_root)
                on_progress(PHASE_EXTRACT, index, len(members))
    except zipfile.BadZipFile as e:
        raise UpdateInstallError(f"zip 파일이 손상되었습니다: {e}") from None
    return os.path.join(dest_root, APP_FOLDER_NAME)


def updater_path_in(app_dir: str) -> str:
    return os.path.join(app_dir, "_internal", UPDATER_BUNDLE_DIR, UPDATER_EXE_NAME)


def validate_app_dir(app_dir: str) -> None:
    """풀어 둔 새 버전에 exe / _internal / 설치기가 모두 있는지 확인합니다."""
    required = (os.path.join(app_dir, APP_EXE_NAME), os.path.join(app_dir, "_internal"), updater_path_in(app_dir))
    missing = [os.path.relpath(path, app_dir) for path in required if not os.path.exists(path)]
    if missing:
        raise UpdateInstallError(
            "새 버전에 자동 설치에 필요한 파일이 없습니다: " + ", ".join(missing)
            + "\n릴리스 페이지에서 직접 받으세요."
        )


# ──────────────────────────────────────────────
# 전체 준비 / 설치기 실행
# ──────────────────────────────────────────────

def prepare_update(result: UpdateCheckResult, on_progress: ProgressCallback,
                   is_cancelled: Callable[[], bool], work_root: str = UPDATE_WORK_ROOT) -> PreparedUpdate:
    """다운로드 → 체크섬 비교 → 압축 해제 → 확인. 실패 / 취소는 UpdateInstallError (작업 폴더는 지움)."""
    if result.package is None:
        raise UpdateInstallError("릴리스에 배포 zip 이 없습니다. 릴리스 페이지에서 직접 받으세요.")

    shutil.rmtree(work_root, ignore_errors=True)  # 지난 업데이트에서 남은 파일
    work_dir = os.path.join(work_root, result.latest_version)
    os.makedirs(work_dir, exist_ok=True)
    try:
        on_progress(PHASE_CHECKSUM, 0, 0)
        expected = expected_sha256(result)

        zip_path = os.path.join(work_dir, result.package.name)
        download_file(result.package, zip_path, on_progress, is_cancelled)

        actual = sha256_of_file(zip_path, on_progress)
        if actual != expected:
            raise UpdateInstallError(
                "내려받은 파일의 체크섬이 릴리스와 다릅니다. 손상되었거나 바뀐 파일일 수 있어 설치하지 않습니다.\n\n"
                f"기대값: {expected}\n실제값: {actual}"
            )

        new_app_dir = extract_package(zip_path, os.path.join(work_dir, "extracted"), on_progress, is_cancelled)
        validate_app_dir(new_app_dir)
        os.remove(zip_path)
    except UpdateInstallError:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise
    except OSError as e:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise UpdateInstallError(f"업데이트 파일을 준비하지 못했습니다: {e}") from None

    return PreparedUpdate(
        version=result.latest_version,
        new_app_dir=new_app_dir,
        updater_path=updater_path_in(new_app_dir),
        log_path=os.path.join(work_root, "update.log"),
    )


def updater_command(prepared: PreparedUpdate, app_dir: str = APP_DIR, pid: Optional[int] = None) -> list:
    return [
        prepared.updater_path,
        "--pid", str(os.getpid() if pid is None else pid),
        "--source", prepared.new_app_dir,
        "--target", app_dir,
        "--exe", APP_EXE_NAME,
        "--log", prepared.log_path,
    ]


def launch_updater(prepared: PreparedUpdate, app_dir: str = APP_DIR) -> None:
    """설치기를 앱과 분리된 프로세스로 실행합니다. 호출한 뒤 앱은 바로 종료해야 합니다."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(
            updater_command(prepared, app_dir),
            cwd=os.path.dirname(prepared.updater_path),
            close_fds=True,
            creationflags=flags,
        )
    except OSError as e:
        raise UpdateInstallError(f"설치기를 실행하지 못했습니다: {e}") from None
