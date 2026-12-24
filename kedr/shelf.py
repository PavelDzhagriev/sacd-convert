"""Папка с несколькими дисками: каждый ISO — альбом, DSF в одной папке — один альбом."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from kedr.artwork import allow
from kedr.check import estimate_bytes, source_warnings
from kedr.models import Area, Disc, EncodeSettings, KedrError, Track
from kedr.naming import format_bytes
from kedr.probe import probe, probe_dsd_file
from kedr.tags import local_cover


@dataclass
class Album:
    source: str
    files: list[Path]
    kind: str
    label: str


def discover(raw: str) -> list[Album]:
    path = _existing(raw)
    if path.is_file():
        return _file_album(path)
    albums: list[Album] = []
    for directory, dirnames, filenames in os.walk(path):
        dirnames[:] = [name for name in sorted(dirnames) if _visible(name)]
        folder = Path(directory)
        isos = [_file(folder, name) for name in sorted(filenames) if name.lower().endswith(".iso") and _visible(name)]
        dsfs = [
            _file(folder, name)
            for name in sorted(filenames)
            if name.lower().endswith((".dsf", ".dff")) and _visible(name)
        ]
        for iso in isos:
            albums.append(Album(str(iso), [iso], "iso", iso.stem))
        if dsfs:
            albums.append(Album(str(folder), dsfs, "dsf", folder.name))
    if not albums:
        raise KedrError("В папке нет SACD ISO, DSF и DFF.")
    return albums


def load_disc(album: Album) -> Disc:
    if album.kind == "iso" or len(album.files) == 1:
        return probe(str(album.files[0]))
    probed = [probe_dsd_file(path) for path in album.files]
    tracks: list[Track] = []
    files: dict[int, str] = {}
    for number, (path, disc) in enumerate(zip(album.files, probed), start=1):
        track = disc.areas[0].tracks[0]
        track.number = number
        if not track.title:
            track.title = path.stem
        tracks.append(track)
        files[number] = str(path)
    first = probed[0]
    channels = max(item.areas[0].channels for item in probed)
    mode = "stereo" if channels <= 2 else "multi"
    label = "Стерео" if channels <= 2 else f"{channels} кан."
    disc = Disc(
        source=str(album.files[0]),
        kind="dsf",
        title=first.title or album.label,
        artist=first.artist,
        genre=first.genre,
        date=first.date,
        areas=[Area(index=0, mode=mode, label=label, channels=channels, tracks=tracks)],
        track_files=files,
    )
    return disc


def estimate_shelf(raw: str, settings: EncodeSettings, output_dir: str) -> dict:
    settings.validate()
    albums = discover(raw)
    items = []
    warnings: list[str] = []
    suspicious = 0
    total_bytes = 0
    total_seconds = 0.0
    total_tracks = 0
    for index, album in enumerate(albums):
        disc = load_disc(album)
        area = _area(disc)
        local: list[str] = []
        if album.kind != "iso":
            for path in album.files:
                local.extend(source_warnings(path))
        for track in area.tracks:
            if track.duration_seconds <= 0:
                local.append(f"Дорожка {track.number}: нулевая длина.")
        seconds = sum(track.duration_seconds for track in area.tracks)
        amount = estimate_bytes(settings, seconds, area.channels or 2)
        tagged = [f"{album.label}: {item}" for item in local]
        warnings.extend(tagged)
        suspicious += len(local)
        total_bytes += amount
        total_seconds += seconds
        total_tracks += len(area.tracks)
        found = local_cover(Path(album.source))
        items.append(
            {
                "index": index,
                "label": album_label(album, disc),
                "artist": disc.artist,
                "source": album.source,
                "kind": album.kind,
                "tracks": len(area.tracks),
                "songs": [
                    {
                        "number": track.number,
                        "title": track.title,
                        "seconds": round(track.duration_seconds, 3),
                    }
                    for track in area.tracks
                ],
                "cover": allow(found) if found else "",
                "seconds": round(seconds, 3),
                "bytes": amount,
                "channels": area.channels,
                "warnings": tagged,
            }
        )
    anchor = _anchor(output_dir)
    free = shutil.disk_usage(anchor).free if anchor else 0
    if anchor and total_bytes > free:
        warnings.append("Свободного места меньше, чем займёт результат.")
    summary = (
        f"{len(albums)} альб., {total_tracks} дор., около {format_bytes(total_bytes)}. "
        f"Подозрительных файлов: {suspicious}."
    )
    return {
        "mode": "shelf",
        "root": str(_existing(raw)),
        "albums": items,
        "tracks": total_tracks,
        "seconds": round(total_seconds, 3),
        "bytes": total_bytes,
        "free_bytes": free,
        "warnings": warnings,
        "summary": summary,
    }


def album_label(album: Album, disc: Disc) -> str:
    title = (disc.title or "").strip()
    if album.kind == "iso":
        return title or album.label
    if title and title != album.files[0].stem:
        return title
    return album.label


def _area(disc: Disc) -> Area:
    if disc.kind != "iso":
        return disc.areas[0]
    for area in disc.areas:
        if area.mode == "stereo":
            return area
    return disc.areas[0]


def _anchor(raw: str) -> Path | None:
    if not raw or not str(raw).strip():
        return None
    path = Path(str(raw).strip()).expanduser()
    if path.is_dir():
        return path
    if path.parent.is_dir():
        return path.parent
    return None


def _existing(raw: str) -> Path:
    if not raw or not str(raw).strip():
        raise KedrError("Укажите папку с дисками или один файл.")
    path = Path(str(raw).strip()).expanduser().resolve()
    if not path.exists():
        raise KedrError(f"Папка не найдена: {path}")
    return path


def _file_album(path: Path) -> list[Album]:
    suffix = path.suffix.lower()
    if suffix == ".iso":
        return [Album(str(path), [path], "iso", path.stem)]
    if suffix in {".dsf", ".dff"}:
        return [Album(str(path), [path], "dsf", path.stem)]
    raise KedrError("Нужен образ SACD (.iso), файл DSF или DFF, либо папка с ними.")


def _file(folder: Path, name: str) -> Path:
    return folder / name


def _visible(name: str) -> bool:
    return not name.startswith(".")
