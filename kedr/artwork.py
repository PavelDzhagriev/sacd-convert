"""Картинки, которые сервер уже сам нашёл. Чужой путь не отдаём."""

from __future__ import annotations

import threading
from pathlib import Path

_lock = threading.Lock()
_allowed: set[str] = set()
_IMAGES = {".jpg", ".jpeg", ".png", ".webp"}


def allow(path: Path) -> str:
    resolved = str(path.resolve())
    with _lock:
        _allowed.add(resolved)
    return resolved


def allowed(raw: str) -> Path | None:
    try:
        path = Path(raw).expanduser().resolve()
    except OSError:
        return None
    with _lock:
        known = str(path) in _allowed
    if not known or path.suffix.lower() not in _IMAGES or not path.is_file():
        return None
    return path
