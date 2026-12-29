"""Один проход по готовому файлу: EBU R128 и пики.

Сэмплы не меняются. Для FLAC из этих чисел пишутся метки REPLAYGAIN_*.
Повторный вызов читает .kedr-measure.json и не гоняет анализ ещё раз.
Спектр считается в окне по готовому файлу, картинка на диск не пишется.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from kedr.dsd import remux_file
from kedr.layout import wave_mask
from kedr.models import Cancelled, EncodeSettings, KedrError
from kedr.queuefile import write_log
from kedr.tools import ProcSlot, ffmpeg_path, ffprobe_path, run_piped, utf8_env

# ReplayGain 2.0: цель −18 LUFS, в теге это исторические 89 дБ.
REFERENCE_LUFS = -18.0
REFERENCE_TAG = "89.0 dB"
_CACHE = ".kedr-measure.json"

_INTEGRATED = re.compile(r"^\s*I:\s+(-?\d+(?:\.\d+)?)\s+LUFS\s*$", re.M)
_DURATION = re.compile(r"Duration:\s+(\d+):(\d+):(\d+(?:\.\d+)?)")
_PEAK_DBFS = re.compile(r"Peak:\s+(-?\d+(?:\.\d+)?)\s+dBFS")
_ASTATS_PEAK = re.compile(r"Peak level dB:\s+(-?\d+(?:\.\d+)?)")
_ASTATS_MAX = re.compile(r"Max level:\s+(-?\d+(?:\.\d+)?)")


@dataclass
class Reading:
    path: str
    lufs: float
    peak_db: float
    peak: float
    clipping: bool
    seconds: float
    spectrum: str = ""


def gain_db(lufs: float) -> float:
    return REFERENCE_LUFS - lufs


def gain_text(lufs: float) -> str:
    return f"{gain_db(lufs):+.2f} dB"


def peak_text(linear: float) -> str:
    return f"{linear:.6f}"


def album_lufs(readings: list[Reading]) -> float:
    """Громкость альбома из уже измеренных дорожек, без второго прохода."""
    total = sum(max(0.0, item.seconds) for item in readings)
    if total <= 0:
        return readings[0].lufs
    energy = sum(max(0.0, item.seconds) * (10 ** (item.lufs / 10.0)) for item in readings)
    if energy <= 0:
        return readings[0].lufs
    return 10.0 * math.log10(energy / total)


def publish(
    album_dir: Path,
    files: list[Path],
    settings: EncodeSettings,
    stop: threading.Event,
    slot: ProcSlot,
) -> list[Reading]:
    if not files:
        return []
    readings: list[Reading] = []
    problems: list[str] = []
    for path in files:
        if stop.is_set():
            raise Cancelled()
        try:
            readings.append(ensure(path, album_dir, stop, slot))
        except KedrError as exc:
            problems.append(f"{path.name}: {exc}")
    _write_levels(album_dir, readings, problems, settings)
    if settings.format != "flac" or not readings:
        return readings
    shared_gain = gain_text(album_lufs(readings))
    shared_peak = peak_text(max(item.peak for item in readings))
    for item in readings:
        if stop.is_set():
            raise Cancelled()
        tags = {
            "REPLAYGAIN_TRACK_GAIN": gain_text(item.lufs),
            "REPLAYGAIN_TRACK_PEAK": peak_text(item.peak),
            "REPLAYGAIN_ALBUM_GAIN": shared_gain,
            "REPLAYGAIN_ALBUM_PEAK": shared_peak,
            "REPLAYGAIN_REFERENCE_LOUDNESS": REFERENCE_TAG,
        }
        if settings.channels > 2:
            # Перепаковка FLAC на шаге меток теряет эту маску. Возвращаем.
            tags["WAVEFORMATEXTENSIBLE_CHANNEL_MASK"] = wave_mask(settings.layout)
        stamp(Path(item.path), tags)
        _remember_mtime(album_dir, Path(item.path))
    return readings


def ensure(path: Path, album_dir: Path, stop: threading.Event, slot: ProcSlot) -> Reading:
    cached = _cached(album_dir, path)
    if cached is not None:
        cached.spectrum = str(path)
        return cached
    reading = _measure(path, stop, slot)
    reading.spectrum = str(path)
    _store(album_dir, path, reading)
    return reading


def stamp(path: Path, tags: dict[str, str]) -> None:
    if _tags_match(path, tags):
        return
    temporary = path.with_name(f".{path.name}.rg.flac")
    cmd = [str(ffmpeg_path()), "-y", "-hide_banner", "-loglevel", "error", "-i", str(path), "-map", "0", "-c", "copy"]
    for key, value in tags.items():
        cmd.extend(["-metadata", f"{key}={value}"])
    cmd.append(str(temporary))
    try:
        completed = subprocess.run(cmd, check=False, capture_output=True, env=utf8_env())
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise KedrError(f"Не удалось записать метки громкости: {exc}") from exc
    if completed.returncode != 0 or not temporary.is_file():
        temporary.unlink(missing_ok=True)
        detail = (completed.stderr or b"").decode("utf-8", "replace").strip()
        raise KedrError(detail or "Не удалось записать метки громкости.")
    os.replace(temporary, path)


def parse_report(text: str) -> tuple[float, float, float, bool]:
    summary = text.split("Integrated loudness:", 1)
    integrated = _INTEGRATED.search(summary[1] if len(summary) == 2 else text)
    if not integrated:
        raise KedrError("ffmpeg не сообщил громкость EBU R128.")
    lufs = float(integrated.group(1))
    sample = text.split("Sample peak:", 1)
    peak_section = sample[1].split("True peak:", 1)[0] if len(sample) == 2 else ""
    peaks = [float(item) for item in _PEAK_DBFS.findall(peak_section)]
    overall = text.rsplit("Overall", 1)[-1]
    astats = _ASTATS_PEAK.findall(overall)
    if not peaks and astats:
        peaks = [float(astats[-1])]
    if not peaks:
        raise KedrError("ffmpeg не сообщил пик.")
    peak_db = max(peaks)
    maximum = _ASTATS_MAX.findall(overall)
    max_level = float(maximum[-1]) if maximum else db_to_linear(peak_db)
    clipping = peak_db >= -0.05 or max_level >= 0.999
    return lufs, peak_db, db_to_linear(peak_db), clipping


def db_to_linear(db: float) -> float:
    return 10 ** (db / 20.0)


def _measure(path: Path, stop: threading.Event, slot: ProcSlot) -> Reading:
    source = path
    temporary: Path | None = None
    if path.suffix.lower() == ".dff":
        temporary = path.with_name(f".{path.stem}.measure.dsf")
        remux_file(path, temporary)
        source = temporary
    try:
        code, tail = _run(_levels_command(source), stop, slot)
        text = "\n".join(tail)
        if code not in (0, None):
            raise KedrError("Не удалось измерить громкость и пики.")
        lufs, peak_db, peak, clipping = parse_report(text)
        return Reading(str(path), lufs, peak_db, peak, clipping, _duration(text, source))
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _run(cmd: list[str], stop: threading.Event, slot: ProcSlot) -> tuple[int, list[str]]:
    try:
        return run_piped(cmd, lambda _line: None, stop, slot)
    except Cancelled:
        raise
    except KedrError as exc:
        raise KedrError(str(exc)) from exc


def _levels_command(path: Path) -> list[str]:
    return [
        str(ffmpeg_path()),
        "-hide_banner",
        "-i",
        str(path),
        "-af",
        "ebur128=peak=true,astats=metadata=1:reset=0",
        "-f",
        "null",
        "-",
    ]


def _duration(text: str, path: Path) -> float:
    match = _DURATION.search(text)
    if not match:
        return _probe_duration(path)
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _probe_duration(path: Path) -> float:
    cmd = [
        str(ffprobe_path()),
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(path),
    ]
    try:
        completed = subprocess.run(cmd, check=False, capture_output=True, text=True, env=utf8_env(), timeout=30)
        payload = json.loads(completed.stdout or "{}")
        return float(payload.get("format", {}).get("duration") or 0)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, TypeError, ValueError):
        return 0.0


def _cache_path(album_dir: Path) -> Path:
    return album_dir / _CACHE


def _load(album_dir: Path) -> dict:
    path = _cache_path(album_dir)
    if not path.is_file():
        return {"tracks": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"tracks": {}}
    if not isinstance(payload, dict) or not isinstance(payload.get("tracks"), dict):
        return {"tracks": {}}
    return payload


def _cached(album_dir: Path, path: Path) -> Reading | None:
    entry = _load(album_dir)["tracks"].get(path.name)
    if not isinstance(entry, dict):
        return None
    try:
        if int(entry.get("mtime_ns") or -1) != path.stat().st_mtime_ns:
            return None
        return Reading(
            str(path),
            float(entry["lufs"]),
            float(entry["peak_db"]),
            float(entry["peak"]),
            bool(entry["clipping"]),
            float(entry["seconds"]),
        )
    except (OSError, KeyError, TypeError, ValueError):
        return None


def _store(album_dir: Path, path: Path, reading: Reading) -> None:
    payload = _load(album_dir)
    payload["tracks"][path.name] = _entry(path, reading)
    write_log(_cache_path(album_dir), payload)


def _remember_mtime(album_dir: Path, path: Path) -> None:
    payload = _load(album_dir)
    entry = payload["tracks"].get(path.name)
    if not isinstance(entry, dict):
        return
    try:
        entry["mtime_ns"] = path.stat().st_mtime_ns
    except OSError:
        return
    write_log(_cache_path(album_dir), payload)


def _entry(path: Path, reading: Reading) -> dict:
    return {
        "mtime_ns": path.stat().st_mtime_ns,
        "lufs": reading.lufs,
        "peak_db": reading.peak_db,
        "peak": reading.peak,
        "clipping": reading.clipping,
        "seconds": reading.seconds,
    }


def _tags_match(path: Path, tags: dict[str, str]) -> bool:
    found = _read_tags(path)
    return all(found.get(key) == value for key, value in tags.items())


def _read_tags(path: Path) -> dict[str, str]:
    cmd = [
        str(ffprobe_path()),
        "-v",
        "error",
        "-show_entries",
        "format_tags",
        "-of",
        "json",
        str(path),
    ]
    try:
        completed = subprocess.run(cmd, check=False, capture_output=True, text=True, env=utf8_env(), timeout=30)
        payload = json.loads(completed.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return {}
    raw = payload.get("format", {}).get("tags") or {}
    if not isinstance(raw, dict):
        return {}
    return {str(key).upper(): str(value) for key, value in raw.items()}


def _write_levels(album_dir: Path, readings: list[Reading], problems: list[str], settings: EncodeSettings) -> None:
    lines = [
        "Кедр. Уровни. Сэмплы не менялись.",
        "Спектр смотрите в окне Кедра, в папку он не кладётся.",
    ]
    if settings.lossy:
        lines.append(
            "Формат с потерями: метки REPLAYGAIN не записаны. "
            "Ниже измерение EBU R128, его можно перенести руками."
        )
    elif settings.dsd:
        lines.append(
            "DSD без пересчёта: метки REPLAYGAIN не записаны. "
            "Ниже измерение EBU R128 после перевода в PCM для счёта."
        )
    elif readings:
        lines.append("Метки REPLAYGAIN_* записаны в FLAC. Опора −18 LUFS, в теге это 89.0 dB.")
        lines.append("Громкость альбома — среднее дорожек по энергии и длительности, без второго прохода.")
        lines.append(f"Альбом: {gain_text(album_lufs(readings))}, пик {peak_text(max(item.peak for item in readings))}.")
    for item in readings:
        clip = ", клиппинг" if item.clipping else ""
        lines.append(
            f"{Path(item.path).name}: {item.lufs:.2f} LUFS, пик {item.peak_db:.2f} dBFS, "
            f"{gain_text(item.lufs)}{clip}."
        )
    lines.extend(problems)
    (album_dir / "levels.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
