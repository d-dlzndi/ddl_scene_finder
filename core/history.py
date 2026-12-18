# ddl_scene_finder/core/history.py
"""
SET 이력 (브라우저식 뒤로 / 앞으로). Qt 의존성 없음.

SET 할 때마다 그 시점의 프로젝트 / SOURCE / 씬넘버를 HistoryEntry 로 쌓습니다.
뒤로 간 상태에서 새로 SET 하면 앞쪽 이력은 버려집니다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import FrozenSet, List, Optional


@dataclass(frozen=True)
class HistoryEntry:
    project_path: str                 # 프로젝트 ini 경로
    source_text: str                  # SET 당시 SOURCE 칸의 내용
    used_source: str                  # 마지막으로 씬넘버 추출에 사용된 SOURCE
    values: dict = field(hash=False)  # 확정된 씬넘버
    matched_rules: FrozenSet[str] = frozenset()  # SOURCE 추출 시 일치한 rule ('PATH_WORK.rule' ...)


class History:
    def __init__(self, max_entries: int = 200):
        self._entries: List[HistoryEntry] = []
        self._index = -1
        self._max_entries = max_entries

    @property
    def current(self) -> Optional[HistoryEntry]:
        return self._entries[self._index] if self._index >= 0 else None

    @property
    def can_back(self) -> bool:
        return self._index > 0

    @property
    def can_forward(self) -> bool:
        return self._index < len(self._entries) - 1

    def push(self, entry: HistoryEntry) -> bool:
        """현재 위치 뒤에 entry 를 추가합니다. 현재 항목과 같으면 추가하지 않습니다."""
        if entry == self.current:
            return False
        del self._entries[self._index + 1:]
        self._entries.append(entry)
        if len(self._entries) > self._max_entries:
            del self._entries[0]
        self._index = len(self._entries) - 1
        return True

    def back(self) -> Optional[HistoryEntry]:
        if not self.can_back:
            return None
        self._index -= 1
        return self.current

    def forward(self) -> Optional[HistoryEntry]:
        if not self.can_forward:
            return None
        self._index += 1
        return self.current
