"""Нарезка 30-секундного фрагмента: начало, середина и конец у ближайшей тишины."""

from __future__ import annotations

PIECE = 10.0
WINDOW = 1.2


def snap_to_silence(target: float, marks: list[float], window: float = WINDOW) -> float:
    if target <= 0:
        return 0.0
    close = [mark for mark in marks if abs(mark - target) <= window]
    if not close:
        return target
    return min(close, key=lambda mark: (abs(mark - target), mark))


def plan_slices(duration: float, silence_at) -> list[tuple[float, float]]:
    """Три куска по 10 с. silence_at(цель) возвращает отметки тишины рядом с целью."""
    if duration <= 0:
        return []
    if duration <= PIECE * 3 + 2:
        return [(0.0, round(duration, 3))]
    ideals = (0.0, max(0.0, duration / 2 - PIECE / 2), max(0.0, duration - PIECE))
    slices: list[tuple[float, float]] = []
    for ideal in ideals:
        if ideal < 0.05:
            start = 0.0
        else:
            start = snap_to_silence(ideal, list(silence_at(ideal)))
        start = min(max(0.0, start), max(0.0, duration - 0.4))
        length = min(PIECE, duration - start)
        if length > 0.2:
            slices.append((round(start, 3), round(length, 3)))
    return slices or [(0.0, round(min(duration, PIECE), 3))]
