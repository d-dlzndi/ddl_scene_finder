# ddl_scene_finder/core/window_probe.py
"""
다른 프로그램 창의 제목 / 프로세스 이름을 읽는 Windows API 래퍼 (ctypes, 추가 패키지 없음).
Qt 의존성 없음. Windows 가 아니면 AVAILABLE = False 이고 모든 함수가 빈 값을 돌려줍니다.

    hwnd = foreground_window()
    window_title(hwnd)          # "*Y:/proj/scene.hip - Houdini FX 21.0.440"
    window_process_name(hwnd)   # "houdinifx.exe"

ForegroundWatcher: 맨 앞 창이 바뀔 때마다 콜백을 부릅니다 (SetWinEventHook, 폴링 없음).
콜백은 훅을 건 스레드의 메시지 루프에서 호출되므로, Qt 메인 스레드에서 start() 하면
Qt 이벤트 루프 안에서 안전하게 실행됩니다.
"""

from __future__ import annotations

import os
import sys
from typing import Callable, Optional

AVAILABLE = sys.platform == "win32"

if AVAILABLE:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _GA_ROOTOWNER = 3
    _EVENT_SYSTEM_FOREGROUND = 0x0003
    _WINEVENT_OUTOFCONTEXT = 0x0000
    _WINEVENT_SKIPOWNPROCESS = 0x0002

    _WinEventProc = ctypes.WINFUNCTYPE(
        None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
        wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD,
    )

    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    _user32.GetAncestor.restype = wintypes.HWND
    _user32.IsWindow.argtypes = (wintypes.HWND,)
    _user32.IsWindow.restype = wintypes.BOOL
    _user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    _user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    _user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.SetWinEventHook.argtypes = (
        wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, _WinEventProc,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
    )
    _user32.SetWinEventHook.restype = wintypes.HANDLE
    _user32.UnhookWinEvent.argtypes = (wintypes.HANDLE,)
    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    )
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def foreground_window() -> int:
    """맨 앞(포커스) 창 핸들. 없으면 0."""
    if not AVAILABLE:
        return 0
    return _user32.GetForegroundWindow() or 0


def root_window(hwnd: int) -> int:
    """떠 있는 패널 / 대화상자 창이면 그 주인(메인) 창 핸들."""
    if not AVAILABLE or not hwnd:
        return 0
    return _user32.GetAncestor(hwnd, _GA_ROOTOWNER) or hwnd


def is_window(hwnd: int) -> bool:
    return bool(AVAILABLE and hwnd and _user32.IsWindow(hwnd))


def window_title(hwnd: int) -> str:
    """
    창 제목. 다른 프로세스 창의 제목은 시스템에 보관된 값을 읽으므로
    대상 프로그램이 멈춰 있어도 막히지 않습니다.
    """
    if not AVAILABLE or not hwnd:
        return ""
    length = _user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def window_pid(hwnd: int) -> int:
    if not AVAILABLE or not hwnd:
        return 0
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def window_process_name(hwnd: int) -> str:
    """창을 가진 프로세스의 exe 이름 (예: houdinifx.exe). 권한 문제 등으로 못 읽으면 빈 문자열."""
    pid = window_pid(hwnd)
    if not pid:
        return ""
    handle = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not _kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return os.path.basename(buffer.value)
    finally:
        _kernel32.CloseHandle(handle)


class ForegroundWatcher:
    """맨 앞 창이 바뀔 때 callback(hwnd) 을 부릅니다. 이 프로세스 자신의 창은 알리지 않습니다."""

    def __init__(self, callback: Callable[[int], None]):
        self._callback = callback
        self._hook = None
        self._proc = None  # ctypes 콜백 객체. 참조를 잃으면 크래시하므로 보관합니다.

    @property
    def running(self) -> bool:
        return self._hook is not None

    def start(self) -> bool:
        if not AVAILABLE or self._hook is not None:
            return self._hook is not None

        def _on_event(_hook, _event, hwnd, id_object, _id_child, _thread, _time):
            if id_object != 0 or not hwnd:  # OBJID_WINDOW 만
                return
            try:
                self._callback(hwnd)
            except Exception as e:  # 콜백 예외가 ctypes 경계를 넘지 않도록
                print(f"[ddl_scene_finder] 포커스 감지 처리 실패: {e}")

        self._proc = _WinEventProc(_on_event)
        self._hook = _user32.SetWinEventHook(
            _EVENT_SYSTEM_FOREGROUND, _EVENT_SYSTEM_FOREGROUND, None, self._proc,
            0, 0, _WINEVENT_OUTOFCONTEXT | _WINEVENT_SKIPOWNPROCESS,
        ) or None
        if self._hook is None:
            self._proc = None
        return self._hook is not None

    def stop(self) -> None:
        if self._hook is not None:
            _user32.UnhookWinEvent(self._hook)
        self._hook = None
        self._proc = None


__all__ = [
    "AVAILABLE", "ForegroundWatcher", "foreground_window", "is_window",
    "root_window", "window_pid", "window_process_name", "window_title",
]


def _describe(hwnd: Optional[int] = None) -> str:  # 디버그용: python -m core.window_probe
    hwnd = hwnd or foreground_window()
    return f"{hwnd}  {window_process_name(hwnd)!r}  {window_title(root_window(hwnd))!r}"


if __name__ == "__main__":
    import time
    print("5초 동안 맨 앞 창을 출력합니다. 확인할 프로그램을 클릭하세요.")
    for _ in range(5):
        print(_describe())
        time.sleep(1)
