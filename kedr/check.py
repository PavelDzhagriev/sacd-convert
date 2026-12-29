"""Сухой прогон: оценка размера, место на диске и грубые признаки битого DSF."""

from __future__ import annotations

import shutil
import struct
from pathlib import Path

from kedr.dsd import read_dsd
from kedr.layout import ffmpeg_layout
from kedr.models import Area, Disc, EncodeSettings, KedrError, Track
from kedr.naming import album_dirname, album_title, artist_dirname, format_bytes, plex_track_filename, track_filename, unused_name
from kedr.probe import probe
from kedr.tags import local_cover


def estimate_bytes(settings: EncodeSettings, seconds: float, channels: int) -> int:
    if seconds <= 0:
        return 0
    if settings.lossy:
        return int(seconds * settings.bitrate * 1000 / 8)
    if settings.dsd:
        return int(seconds * 2_822_400 / 8 * max(1, channels))
    return int(seconds * settings.rate * (settings.bits / 8) * max(1, channels) * 0.62)


def dsf_warnings(path: Path) -> list[str]:
    try:
        header = path.read_bytes()[:96]
        actual = path.stat().st_size
    except OSError as exc:
        return [f"Не удалось прочитать DSF: {exc}"]
    if len(header) < 80 or not header.startswith(b"DSD "):
        return ["Файл не похож на DSF."]
    warnings: list[str] = []
    declared = struct.unpack_from("<Q", header, 12)[0]
    if declared and declared != actual:
        warnings.append("Размер DSF не сходится с заголовком.")
    if header[28:32] != b"fmt ":
        warnings.append("В DSF нет блока fmt.")
        return warnings
    channels = struct.unpack_from("<I", header, 52)[0]
    sample_rate = struct.unpack_from("<I", header, 56)[0]
    sample_count = struct.unpack_from("<Q", header, 64)[0]
    if channels < 1 or channels > 6:
        warnings.append("В заголовке DSF странное число каналов.")
    if sample_rate < 2_822_400:
        warnings.append("В заголовке DSF слишком низкая частота DSD.")
    if sample_count <= 0:
        warnings.append("В заголовке DSF нулевая длина.")
    elif actual < 80 + (sample_count // 8) * channels // 2:
        warnings.append("DSF короче, чем обещает счётчик сэмплов.")
    return warnings


def dry_run(
    source: str,
    output_dir: str,
    settings: EncodeSettings,
    mode: str,
    numbers: list[int] | None,
    server_folder: str = "",
    cover: str = "",
) -> dict:
    settings.validate()
    disc = probe(source)
    area = disc.areas[0] if disc.kind != "iso" else disc.area(mode)
    tracks = _pick(area, numbers)
    if settings.lossy and area.channels > 2:
        raise KedrError("MP3, Opus и AAC хранят только моно и стерео. Для многоканальной зоны выберите FLAC.")
    return inspect(disc, area, tracks, settings, output_dir, server_folder, cover)


def _pick(area: Area, numbers: list[int] | None) -> list[Track]:
    if not numbers:
        return list(area.tracks)
    by_number = {track.number: track for track in area.tracks}
    missing = [number for number in numbers if number not in by_number]
    if missing:
        listed = ", ".join(str(number) for number in sorted(set(missing)))
        raise KedrError(f"На диске нет дорожек: {listed}.")
    chosen: list[Track] = []
    seen: set[int] = set()
    for number in numbers:
        if number in seen:
            continue
        seen.add(number)
        chosen.append(by_number[number])
    if not chosen:
        raise KedrError("Не выбрано ни одной дорожки.")
    return chosen


def inspect(
    disc: Disc,
    area: Area,
    tracks: list[Track],
    settings: EncodeSettings,
    output_dir: str,
    server_folder: str = "",
    cover: str = "",
) -> dict:
    warnings: list[str] = []
    if disc.kind != "iso":
        warnings.extend(source_warnings(Path(disc.source)))
    for track in tracks:
        if track.duration_seconds <= 0:
            warnings.append(f"Дорожка {track.number}: нулевая длина.")
    seconds = sum(track.duration_seconds for track in tracks)
    estimate = estimate_bytes(settings, seconds, area.channels or 2)
    anchor = _anchor(output_dir)
    free = shutil.disk_usage(anchor).free if anchor else 0
    if anchor and estimate > free:
        warnings.append("Свободного места меньше, чем займёт результат.")
    picture = planned_cover(disc.source, cover)
    files = album_files(tracks, settings, picture is not None)
    album_dir = planned_album_dir(output_dir, disc, area, "Укажите папку, куда сохранить файлы.")
    server_dir = ""
    server_files: list[str] = []
    if server_folder.strip():
        server_dir = str(planned_plex_dir(server_folder, disc, area, "Укажите папку сервера."))
        server_files = plex_album_files(tracks, settings, picture is not None)
        server_anchor = _anchor(server_folder)
        if server_anchor and estimate > shutil.disk_usage(server_anchor).free:
            warnings.append("В папке сервера свободного места меньше, чем займёт результат.")
    if server_dir and picture is None:
        warnings.append("Обложки нет: cover.jpg рядом с альбомом не появится.")
    summary = (
        f"Будет преобразовано {len(tracks)} дор., около {format_bytes(estimate)}. "
        f"Подозрительных файлов: {len(warnings)}."
    )
    return {
        "tracks": len(tracks),
        "seconds": round(seconds, 3),
        "bytes": estimate,
        "free_bytes": free,
        "warnings": warnings,
        "summary": summary,
        "album_dir": str(album_dir),
        "server_dir": server_dir,
        "files": files,
        "server_files": server_files,
        "cover": str(picture) if picture else "",
        "dry_run": True,
    }


def planned_album_dir(root: str, disc: Disc, area: Area, missing: str) -> Path:
    folder = planned_root(root, missing)
    return folder / unused_name(folder, album_dirname(disc, area))


def planned_plex_dir(root: str, disc: Disc, area: Area, missing: str) -> Path:
    artist = planned_root(root, missing) / artist_dirname(disc)
    return artist / unused_name(artist, album_title(disc, area))


def planned_root(raw: str, missing: str) -> Path:
    if not raw or not raw.strip():
        raise KedrError(missing)
    path = Path(raw.strip()).expanduser()
    if path.exists() and not path.is_dir():
        raise KedrError("Папка назначения оказалась файлом.")
    return path.resolve()


def planned_cover(source: str, explicit: str) -> Path | None:
    if explicit.strip():
        path = Path(explicit.strip()).expanduser().resolve()
        if not path.is_file():
            raise KedrError(f"Обложка не найдена: {path}")
        if path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            raise KedrError("Обложка: JPEG или PNG.")
        return path
    return local_cover(Path(source))


def album_files(tracks: list[Track], settings: EncodeSettings, has_cover: bool) -> list[str]:
    names = [track_filename(track.number, track.title, settings.suffix) for track in tracks]
    if has_cover:
        names.append("cover.jpg")
    names.append("levels.txt")
    return names


def plex_album_files(tracks: list[Track], settings: EncodeSettings, has_cover: bool) -> list[str]:
    names = [plex_track_filename(track.number, track.title, settings.suffix) for track in tracks]
    if has_cover:
        names.append("cover.jpg")
    names.append("levels.txt")
    return names


def plan_disc(
    disc: Disc,
    output_dir: str,
    settings: EncodeSettings,
    mode: str,
    server_folder: str = "",
    cover: str = "",
) -> dict:
    area = disc.areas[0] if disc.kind != "iso" else disc.area(mode)
    tracks = list(area.tracks)
    if not tracks:
        raise KedrError("Не выбрано ни одной дорожки.")
    return inspect(disc, area, tracks, settings, output_dir, server_folder, cover)


def plan_lines(report: dict) -> list[str]:
    lines = ["Проверка, без записи.", f"Локальная папка: {report['album_dir']}"]
    if report.get("server_dir"):
        lines.append(f"Папка сервера: {report['server_dir']}")
        lines.append("Файлы:")
        lines.extend(f"  {name}" for name in report.get("server_files") or [])
        return lines
    lines.append("Файлы:")
    lines.extend(f"  {name}" for name in report.get("files") or [])
    return lines


def verify_output(path: Path, settings: EncodeSettings, expected: float) -> str | None:
    if not path.is_file() or path.stat().st_size < 32:
        return "Файл пустой или не записался."
    if settings.dsd:
        return _verify_dsd(path, settings, expected)
    try:
        info = _probe(path)
    except KedrError as exc:
        return str(exc)
    streams = [item for item in info.get("streams", []) if item.get("codec_type") == "audio"]
    if not streams:
        return "В файле нет звука."
    expected_codec = {"flac": "flac", "mp3": "mp3", "opus": "opus", "aac": "aac"}[settings.format]
    if streams[0].get("codec_name") != expected_codec:
        return f"Ожидался {settings.label}, получился другой кодек."
    if settings.channels > 2:
        got_channels = int(streams[0].get("channels") or 0)
        if got_channels != settings.channels:
            return f"Ожидалось {settings.channels} каналов, получилось {got_channels}."
        wanted = ffmpeg_layout(settings.layout)
        got_layout = streams[0].get("channel_layout") or ""
        if got_layout and got_layout != wanted:
            return f"Раскладка {got_layout} вместо {wanted}."
    if expected > 0.5:
        try:
            got = float(info.get("format", {}).get("duration") or 0)
        except (TypeError, ValueError):
            got = 0.0
        if got <= 0 or abs(got - expected) > max(0.75, expected * 0.05):
            return "Длина файла не сходится с дорожкой."
    return None


def _verify_dsd(path: Path, settings: EncodeSettings, expected: float) -> str | None:
    if path.suffix.lower() != f".{settings.suffix}":
        return f"Ожидался {settings.label}, получился другой кодек."
    try:
        track = read_dsd(path)
    except KedrError as exc:
        return str(exc)
    if expected > 0.5 and (track.seconds <= 0 or abs(track.seconds - expected) > max(0.75, expected * 0.05)):
        return "Длина файла не сходится с дорожкой."
    return None


def source_warnings(path: Path) -> list[str]:
    if path.suffix.lower() == ".dff":
        try:
            read_dsd(path)
        except KedrError as exc:
            return [str(exc)]
        return []
    return dsf_warnings(path)


def _anchor(raw: str) -> Path | None:
    if not raw or not raw.strip():
        return None
    path = Path(raw.strip()).expanduser()
    if path.is_dir():
        return path
    parent = path.parent
    if parent.is_dir():
        return parent
    return None


def _probe(path: Path) -> dict:
    import json
    import subprocess

    from kedr.tools import ffprobe_path, utf8_env

    try:
        completed = subprocess.run(
            [
                str(ffprobe_path()),
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            check=False,
            capture_output=True,
            text=True,
            env=utf8_env(),
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise KedrError("Не удалось проверить готовый файл.") from exc
    if completed.returncode != 0:
        raise KedrError("Не удалось проверить готовый файл.")
    try:
        payload = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise KedrError("Не удалось проверить готовый файл.") from exc
    return payload if isinstance(payload, dict) else {}
