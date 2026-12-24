from __future__ import annotations

import re
from pathlib import Path

from kedr.models import Area, Disc

_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
_SPACE = re.compile(r"\s+")
_LOCAL_TRACK = re.compile(r"^(\d{2,3}) (?!- )(.+)$")


def sanitize(name: str, fallback: str) -> str:
    cleaned = _SPACE.sub(" ", _UNSAFE.sub(" ", name)).strip(" .")
    return (cleaned[:80] or fallback).strip()


def artist_dirname(disc: Disc) -> str:
    return sanitize(disc.artist, "Неизвестный исполнитель")


def album_title(disc: Disc, area: Area) -> str:
    title = sanitize(disc.title, "Без названия")
    if area.mode != "stereo":
        title += f" ({area.label})"
    return title


def album_dirname(disc: Disc, area: Area) -> str:
    return f"{artist_dirname(disc)} — {album_title(disc, area)}"


def unused_name(parent: Path, name: str) -> str:
    if not (parent / name).exists():
        return name
    index = 2
    while (parent / f"{name} ({index})").exists():
        index += 1
    return f"{name} ({index})"


def split_album_dirname(name: str) -> tuple[str, str]:
    artist, sep, album = name.partition(" — ")
    if not sep or not album:
        return sanitize(name, "Неизвестный исполнитель"), "Без названия"
    return artist, album


def preview_filename(number: int, title: str, extension: str = "flac") -> str:
    name = track_filename(number, title, extension)
    stem, ext = name.rsplit(".", 1)
    return f"{stem}.preview.{ext}"


def track_filename(number: int, title: str, extension: str = "flac") -> str:
    suffix = extension.lstrip(".").lower() or "flac"
    safe = sanitize(title, "")
    if safe:
        return f"{number:02d} {safe}.{suffix}"
    return f"{number:02d}.{suffix}"


def plex_track_filename(number: int, title: str, extension: str = "flac") -> str:
    suffix = extension.lstrip(".").lower() or "flac"
    safe = sanitize(title, "")
    if safe:
        return f"{number:02d} - {safe}.{suffix}"
    return f"{number:02d}.{suffix}"


def plex_filename_from_local(name: str) -> str:
    stem, dot, suffix = name.rpartition(".")
    if not dot:
        return name
    match = _LOCAL_TRACK.match(stem)
    if not match:
        return name
    return f"{match.group(1)} - {match.group(2)}.{suffix}"


def format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_bytes(size: float) -> str:
    if size < 1024**2:
        return f"{size / 1024:.0f} КБ"
    if size < 1024**3:
        return f"{size / 1024**2:.0f} МБ"
    return f"{size / 1024**3:.1f} ГБ".replace(".", ",")
