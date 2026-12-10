"""Bounded, redacted capture of worker stderr for the UI.

Framework-neutral and dependency-free. Memory is capped two ways: at most ``max_lines`` retained lines and at most
``max_line_chars`` characters per line (longer lines are truncated, never stored whole). Older lines are dropped
first and counted, so the UI can say "N earlier lines omitted". Every line is passed through the existing credential
redaction BEFORE truncation; environment variables are never captured or printed by this module.
"""
from __future__ import annotations

import threading
from collections import deque

from .remote.config import redact

DEFAULT_MAX_LINES = 200
DEFAULT_MAX_LINE_CHARS = 500


class BoundedLog:
    def __init__(self, max_lines: int = DEFAULT_MAX_LINES, max_line_chars: int = DEFAULT_MAX_LINE_CHARS):
        self._lines: deque[str] = deque(maxlen=max(1, max_lines))
        self._max_chars = max(16, max_line_chars)
        self._lock = threading.Lock()
        self.dropped = 0
        self.total = 0

    def add(self, line: str) -> None:
        line = redact(line.rstrip("\r\n"))
        if not line.strip():
            return
        if len(line) > self._max_chars:
            line = line[: self._max_chars] + " ...[truncated]"
        with self._lock:
            if len(self._lines) == self._lines.maxlen:
                self.dropped += 1
            self._lines.append(line)
            self.total += 1

    def tail(self, n: int = 20) -> list[str]:
        with self._lock:
            return list(self._lines)[-n:]

    def __len__(self) -> int:
        with self._lock:
            return len(self._lines)
