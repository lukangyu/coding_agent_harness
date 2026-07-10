from __future__ import annotations

from collections import defaultdict


class DeterministicIdProvider:
    def __init__(self, prefix: str = "id") -> None:
        self.prefix = prefix
        self._counters: defaultdict[str, int] = defaultdict(int)

    def new_id(self, kind: str) -> str:
        self._counters[kind] += 1
        return f"{self.prefix}-{kind}-{self._counters[kind]:04d}"
