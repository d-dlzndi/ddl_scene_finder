# ddl_scene_finder/ui/path_checker.py
"""
경로 존재 여부를 백그라운드 스레드에서 확인합니다.

네트워크 드라이브(Y:, Z: ...)에서 os.path.exists() 는 수백 ms ~ 수 초까지 블로킹될 수 있어
UI 스레드에서 호출하면 창이 멈춥니다. 여기서는 데몬 워커 스레드가 확인하고,
결과는 Qt 시그널(큐 연결)로 UI 스레드에 전달됩니다.

    checker = PathExistenceChecker(parent=self)
    checker.checked.connect(lambda path, exists: ...)
    checker.check(["Y:/...", "Z:/..."])
"""

from __future__ import annotations

import os
import queue
import threading
from typing import Iterable

from third_party.fxgui_bridge import QtCore

_WORKER_COUNT = 4


class PathExistenceChecker(QtCore.QObject):
    """
    Signals:
        checked(str, bool): (경로, 존재 여부). 항상 UI 스레드에서 수신됩니다.
    """
    checked = QtCore.Signal(str, bool)

    def __init__(self, parent=None, worker_count: int = _WORKER_COUNT):
        super().__init__(parent)
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._queued: set = set()   # 큐에서 대기 중인 경로
        self._running: set = set()  # 워커가 확인 중인 경로
        self._recheck: set = set()  # 확인 중에 다시 요청된 경로 → 끝나면 한 번 더 확인
        self._lock = threading.Lock()
        for index in range(worker_count):
            threading.Thread(
                target=self._worker_loop,
                name=f"PathExistenceChecker-{index}",
                daemon=True,  # 응답 없는 네트워크 경로가 있어도 앱 종료를 막지 않도록
            ).start()

    def check(self, paths: Iterable[str]) -> None:
        """
        경로들의 존재 여부 확인을 요청합니다.
        대기 중인 경로는 중복으로 넣지 않고, 이미 확인 중인 경로는 끝난 뒤 한 번 더 확인합니다.
        (새로고침 직전에 생성/삭제된 폴더도 반영되도록)
        """
        with self._lock:
            for path in dict.fromkeys(p for p in paths if p):
                if path in self._queued:
                    continue
                if path in self._running:
                    self._recheck.add(path)
                    continue
                self._queued.add(path)
                self._queue.put(path)

    def _worker_loop(self) -> None:
        while True:
            path = self._queue.get()
            with self._lock:
                self._queued.discard(path)
                self._running.add(path)
            try:
                exists = os.path.exists(path)
            except (OSError, ValueError):
                exists = False
            with self._lock:
                self._running.discard(path)
                if path in self._recheck:
                    self._recheck.discard(path)
                    self._queued.add(path)
                    self._queue.put(path)
            try:
                self.checked.emit(path, exists)
            except RuntimeError:
                return  # QObject 가 이미 파괴됨 (앱 종료 중)
