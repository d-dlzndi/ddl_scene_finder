# ddl_scene_finder/updater/ddl_updater.py
"""
자동 업데이트 설치기 (별도 exe: ddl_scene_finder_updater.exe).

앱(core.update_installer)이 새 버전 zip 을 내려받아 검증하고 임시 폴더에 푼 뒤, 그 안에 든
**새 버전의 이 설치기**를 실행하고 스스로 종료합니다. 설치기는 앱이 완전히 꺼진 뒤 파일을 바꿉니다.

    ddl_scene_finder_updater.exe --pid 1234 --source <풀어 둔 새 버전 폴더> --target <설치 폴더>
                                 --exe ddl_scene_finder.exe --log <로그 파일>

순서
  1. 앱 프로세스(--pid)가 끝날 때까지 기다림 (최대 60초. 안 끝나면 아무것도 바꾸지 않고 중단)
  2. 설치 폴더의 _internal / exe 를 백업 이름(*.update-old)으로 바꿈 (파일 잠김에 대비해 20초간 재시도)
  3. 새 _internal / exe 를 복사
  4. 성공: 백업 삭제 / 실패: 새로 복사한 것을 지우고 백업을 원래 이름으로 되돌림 (롤백)
  5. 앱 다시 실행 (실패했으면 오류 창을 띄운 뒤 원래 버전으로 실행)

설치 폴더의 다른 파일(config/ 등)은 건드리지 않습니다. 교체 대상은 exe 와 _internal 뿐입니다.

표준 라이브러리만 씁니다 (앱 코드 / Qt 를 import 하지 않음). PyInstaller --onefile --noconsole 로 빌드되며,
앱의 _internal 안이 아니라 임시 폴더(풀어 둔 새 버전)에서 실행되므로 자기 자신을 교체하는 문제가 없습니다.
"""

from __future__ import annotations

import argparse
import datetime
import os
import shutil
import subprocess
import sys
import time
import traceback
from typing import Callable, List, Optional, Tuple

INTERNAL_DIR_NAME = "_internal"
BACKUP_SUFFIX = ".update-old"
APP_EXIT_TIMEOUT_SECONDS = 60
FILE_LOCK_RETRY_SECONDS = 20
_TITLE = "DDL Scene Finder 업데이트"

_log_path: Optional[str] = None


class UpdateFailed(Exception):
    """설치를 끝내지 못함. 메시지는 사용자에게 그대로 보여 줍니다."""


# ──────────────────────────────────────────────
# 로그 / 알림
# ──────────────────────────────────────────────

def log(message: str) -> None:
    line = f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {message}"
    if _log_path:
        try:
            with open(_log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    if sys.stdout is not None:  # --noconsole 빌드에선 stdout 이 없음
        print(line)


def show_error(message: str) -> None:
    """설치기는 창이 없으므로 실패만 Windows 메시지 창으로 알립니다."""
    log(f"오류: {message}")
    if sys.platform != "win32":
        return
    try:
        import ctypes
        MB_ICONERROR, MB_TOPMOST = 0x10, 0x40000
        ctypes.windll.user32.MessageBoxW(None, message, _TITLE, MB_ICONERROR | MB_TOPMOST)
    except Exception:
        pass


# ──────────────────────────────────────────────
# 단계
# ──────────────────────────────────────────────

def wait_for_process_exit(pid: int, timeout_seconds: float) -> bool:
    """pid 프로세스가 끝나면 True. 이미 없으면 바로 True, 시간 안에 안 끝나면 False."""
    if pid <= 0 or sys.platform != "win32":
        return True
    import ctypes
    from ctypes import wintypes
    SYNCHRONIZE, WAIT_OBJECT_0 = 0x00100000, 0
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        return True  # 이미 종료됨
    try:
        return kernel32.WaitForSingleObject(handle, int(timeout_seconds * 1000)) == WAIT_OBJECT_0
    finally:
        kernel32.CloseHandle(handle)


def retry_on_lock(action: Callable[[], None], what: str, timeout_seconds: float = FILE_LOCK_RETRY_SECONDS) -> None:
    """백신 / 인덱서가 잠깐 파일을 잡고 있을 수 있어 OSError 면 잠시 뒤 다시 시도합니다."""
    deadline = time.monotonic() + timeout_seconds
    while True:
        try:
            action()
            return
        except OSError as e:
            if time.monotonic() >= deadline:
                raise UpdateFailed(
                    f"{what} 실패: {e}\n\n앱 창이 여러 개 열려 있거나 다른 프로그램이 파일을 쓰고 있을 수 있습니다.\n"
                    "모두 닫고 다시 시도하세요."
                ) from e
            time.sleep(0.5)


def remove_path(path: str) -> None:
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.remove(path)


def replace_app(source_dir: str, target_dir: str, exe_name: str) -> None:
    """target 의 exe / _internal 을 source 의 것으로 바꿉니다. 실패하면 원래대로 되돌리고 UpdateFailed."""
    new_internal = os.path.join(source_dir, INTERNAL_DIR_NAME)
    new_exe = os.path.join(source_dir, exe_name)
    if not (os.path.isdir(new_internal) and os.path.isfile(new_exe)):
        raise UpdateFailed(f"새 버전 파일이 없습니다: {source_dir}")

    targets = [os.path.join(target_dir, INTERNAL_DIR_NAME), os.path.join(target_dir, exe_name)]
    for current in targets:
        remove_path(current + BACKUP_SUFFIX)  # 지난 업데이트에서 남은 백업

    moved: List[Tuple[str, str]] = []  # (원래 경로, 백업 경로)
    try:
        for current in targets:
            if os.path.lexists(current):
                backup = current + BACKUP_SUFFIX
                retry_on_lock(lambda c=current, b=backup: os.rename(c, b), f"기존 파일 백업 ({os.path.basename(current)})")
                moved.append((current, backup))
                log(f"백업: {current} → {backup}")
        log("새 버전 복사 중...")
        shutil.copytree(new_internal, targets[0])
        shutil.copy2(new_exe, targets[1])
    except Exception as e:
        log(f"복사 실패, 되돌리는 중: {e}")
        _rollback(moved)
        if isinstance(e, UpdateFailed):
            raise
        raise UpdateFailed(f"새 버전을 복사하지 못해 원래 버전으로 되돌렸습니다.\n\n{e}") from e

    for _, backup in moved:
        try:
            remove_path(backup)
        except OSError as e:
            log(f"백업 삭제 실패 (다음 업데이트 때 다시 지움): {backup} ({e})")
    log("교체 완료")


def _rollback(moved: List[Tuple[str, str]]) -> None:
    for current, backup in reversed(moved):
        try:
            remove_path(current)  # 복사하다 만 새 파일
            os.rename(backup, current)
            log(f"되돌림: {backup} → {current}")
        except OSError as e:
            log(f"되돌리기 실패: {current} ({e}). 백업이 {backup} 에 남아 있습니다.")


def start_app(target_dir: str, exe_name: str) -> None:
    exe_path = os.path.join(target_dir, exe_name)
    if not os.path.isfile(exe_path):
        log(f"실행 파일이 없어 다시 실행하지 않음: {exe_path}")
        return
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([exe_path], cwd=target_dir, close_fds=True, creationflags=flags)
    log(f"앱 실행: {exe_path}")


# ──────────────────────────────────────────────
# 진입점
# ──────────────────────────────────────────────

def run(pid: int, source_dir: str, target_dir: str, exe_name: str, restart: bool = True) -> bool:
    """설치 전체. 성공하면 True. 실패는 오류 창으로 알리고 False."""
    log(f"업데이트 시작: {source_dir} → {target_dir} (앱 pid {pid})")
    if not wait_for_process_exit(pid, APP_EXIT_TIMEOUT_SECONDS):
        show_error(f"앱이 {APP_EXIT_TIMEOUT_SECONDS}초 안에 종료되지 않아 업데이트를 중단했습니다.\n(바뀐 파일 없음)")
        return False

    ok = False
    try:
        replace_app(source_dir, target_dir, exe_name)
        ok = True
    except UpdateFailed as e:
        show_error(f"{e}\n\n로그: {_log_path}")
    except Exception:
        show_error(f"알 수 없는 오류로 업데이트하지 못했습니다.\n\n{traceback.format_exc()}\n로그: {_log_path}")

    if restart:
        try:
            start_app(target_dir, exe_name)
        except OSError as e:
            show_error(f"앱을 다시 실행하지 못했습니다: {e}")
    return ok


def main(argv: Optional[List[str]] = None) -> int:
    global _log_path
    parser = argparse.ArgumentParser(description="ddl_scene_finder 업데이트 설치기")
    parser.add_argument("--pid", type=int, default=0, help="끝날 때까지 기다릴 앱 프로세스 id")
    parser.add_argument("--source", required=True, help="풀어 둔 새 버전 폴더 (exe + _internal)")
    parser.add_argument("--target", required=True, help="설치 폴더 (교체할 exe + _internal 이 있는 곳)")
    parser.add_argument("--exe", required=True, help="앱 실행 파일 이름")
    parser.add_argument("--log", default=None, help="로그 파일 경로")
    parser.add_argument("--no-restart", action="store_true", help="설치 후 앱을 다시 실행하지 않음 (테스트용)")
    args = parser.parse_args(argv)
    _log_path = args.log
    ok = run(args.pid, os.path.abspath(args.source), os.path.abspath(args.target), args.exe,
             restart=not args.no_restart)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
