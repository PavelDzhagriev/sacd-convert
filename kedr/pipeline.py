from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import threading
import uuid
from dataclasses import replace
from pathlib import Path

from kedr.check import planned_root, verify_output
from kedr.dsd import dsd_rate, remux_file
from kedr.gapless import concat_dsf, plan_sample_boundaries
from kedr.layout import channel_order, channelmap_filter, resolve_layout, wave_mask
from kedr.library import PlexTarget, commit_folder, place_library_album, publish_album, require_plex_pcm
from kedr.lookup import fetch_cover, lookup_release
from kedr.measure import publish
from kedr.models import Area, Cancelled, Disc, EncodeSettings, KedrError, MULTI_RATES, Track, TrackSkipped
from kedr.naming import album_dirname, album_title, artist_dirname, preview_filename, track_filename
from kedr.preview import plan_slices
from kedr.probe import probe, resolve_source
from kedr.tags import local_cover, metadata_for
from kedr.tools import (
    ProcSlot,
    ffmpeg_has_aac,
    ffmpeg_has_lame,
    ffmpeg_has_opus,
    ffmpeg_has_soxr,
    ffmpeg_path,
    ffprobe_path,
    run_piped,
    sacd_extract_path,
    utf8_env,
)

_COMPLETED = re.compile(r"Completed:\s*(\d+)%")
_TOTAL = re.compile(r"Total:\s*(\d+)%")
_OUT_TIME = re.compile(r"out_time=(\d+):(\d+):(\d+(?:\.\d+)?)")
_FILE_NUMBER = re.compile(r"^(\d{2,3})\b")
_SILENCE_END = re.compile(r"silence_end:\s*([0-9.]+)")


class Reporter:
    def phase(self, phase: str, message: str) -> None:
        return None

    def extract_percent(self, value: float) -> None:
        return None

    def track(
        self,
        number: int,
        status: str,
        percent: float | None = None,
        path: str | None = None,
        error: str | None = None,
    ) -> None:
        return None

    def should_stop(self) -> bool:
        return False

    def wait_turn(self) -> None:
        return None

    def should_skip(self, number: int) -> bool:
        return False

    def next_track(self, waiting: list[Track]) -> Track | None:
        return waiting[0] if waiting else None

    def begin_track(self, number: int) -> None:
        return None

    def end_track(self) -> None:
        return None

    def bind_log(self, folder: Path, profile: str = "") -> None:
        return None

    def attach_spectrum(self, readings: list) -> None:
        return None

    def relocate(self, source: Path, dest: Path) -> None:
        return None

    def committed(self, folder: Path, files: list[Path]) -> None:
        return None

    def skipping_current(self) -> bool:
        return False


def convert(
    source: str,
    output_dir: str,
    settings: EncodeSettings,
    mode: str = "stereo",
    track_numbers: list[int] | None = None,
    reporter: Reporter | None = None,
    stop: threading.Event | None = None,
    slot: ProcSlot | None = None,
    *,
    cover: str = "",
    tags: dict | None = None,
    musicbrainz: bool = False,
    profile: str = "",
    plex: PlexTarget | None = None,
    server_folder: str = "",
) -> tuple[Path, list[Path]]:
    report = reporter or Reporter()
    stop = stop or threading.Event()
    slot = slot or ProcSlot()
    require_plex_pcm(settings.format, plex)
    disc, area, chosen, album_dir, extra, picture = _prepare(
        source, output_dir, settings, mode, track_numbers, stop, slot, cover, musicbrainz
    )
    return _convert_ready(
        disc, area, chosen, album_dir, extra, picture, settings, report, stop, slot, tags, profile, plex, server_folder
    )


def convert_loaded(
    disc: Disc,
    output_dir: str,
    settings: EncodeSettings,
    reporter: Reporter | None = None,
    stop: threading.Event | None = None,
    slot: ProcSlot | None = None,
    *,
    cover: str = "",
    tags: dict | None = None,
    musicbrainz: bool = False,
    profile: str = "",
    plex: PlexTarget | None = None,
    server_folder: str = "",
) -> tuple[Path, list[Path]]:
    report = reporter or Reporter()
    stop = stop or threading.Event()
    slot = slot or ProcSlot()
    settings.validate()
    require_plex_pcm(settings.format, plex)
    area = _preferred_area(disc)
    chosen = list(area.tracks)
    if not chosen:
        raise KedrError("Не выбрано ни одной дорожки.")
    if settings.lossy and area.channels > 2:
        raise KedrError("MP3, Opus и AAC хранят только моно и стерео. Для многоканальной зоны выберите FLAC.")
    album_dir = _output_dir(output_dir) / album_dirname(disc, area)
    extra: dict = {}
    if musicbrainz:
        extra = lookup_release(disc.artist, disc.title)
    picture = _resolve_cover(disc, cover, str(extra.get("mbid") or "") if musicbrainz else "")
    return _convert_ready(
        disc, area, chosen, album_dir, extra, picture, settings, report, stop, slot, tags, profile, plex, server_folder
    )


def _preferred_area(disc: Disc) -> Area:
    if disc.kind != "iso":
        return disc.areas[0]
    for area in disc.areas:
        if area.mode == "stereo":
            return area
    return disc.areas[0]


def _resolve_channels(settings: EncodeSettings, area: Area) -> EncodeSettings:
    """Каналы и раскладка берутся из зоны. Стерео (<=2) остаётся как есть."""
    channels = area.channels or 2
    layout = resolve_layout(channels, settings.layout, settings.surround)
    if channels > 2:
        wanted = len(channel_order(layout))
        if wanted != channels:
            raise KedrError(
                f"Раскладка {layout} — на {wanted} каналов, а на диске {channels}."
            )
    tuned = replace(settings, channels=channels, layout=layout)
    if channels > 2 and not tuned.dsd and tuned.rate not in MULTI_RATES:
        # Многоканал храним на кратностях DSD: 88,2 / 176,4 / 352,8 кГц.
        tuned = replace(tuned, rate=min(MULTI_RATES, key=lambda value: abs(value - tuned.rate)))
    tuned.validate()
    return tuned


def _convert_ready(
    disc: Disc,
    area: Area,
    chosen: list[Track],
    album_dir: Path,
    extra: dict,
    picture: Path | None,
    settings: EncodeSettings,
    report: Reporter,
    stop: threading.Event,
    slot: ProcSlot,
    tags: dict | None,
    profile: str,
    plex: PlexTarget | None = None,
    server_folder: str = "",
) -> tuple[Path, list[Path]]:
    settings = _resolve_channels(settings, area)
    if settings.gapless:
        return _convert_gapless(
            disc, area, chosen, album_dir, extra, picture, settings, report, stop, slot,
            tags, profile, plex, server_folder,
        )
    for track in chosen:
        report.track(track.number, "pending", 0)

    destination_root = album_dir.parent
    staging = destination_root / f".kedr-tmp-{uuid.uuid4().hex}"
    work = destination_root / f".kedr-work-{uuid.uuid4().hex[:8]}"
    staging.mkdir()
    work.mkdir()
    report.bind_log(staging, profile)
    written: list[Path] = []
    failures: list[str] = []
    published = False
    try:
        sources = _materialize(disc, area, chosen, work, report, stop, slot, settings)
        report.phase("encode", f"Пишу {settings.label}")
        waiting = list(chosen)
        while waiting:
            report.wait_turn()
            if stop.is_set():
                raise Cancelled()
            for track in [item for item in waiting if report.should_skip(item.number)]:
                waiting.remove(track)
                report.track(track.number, "skipped", 0)
            track = report.next_track(waiting)
            if track is None:
                break
            waiting.remove(track)
            if report.should_skip(track.number):
                report.track(track.number, "skipped", 0)
                continue
            target = staging / track_filename(track.number, track.title, settings.suffix)
            report.begin_track(track.number)
            report.track(track.number, "encoding", 0)
            try:
                _encode(
                    sources[track.number],
                    target,
                    disc,
                    area,
                    track,
                    settings,
                    report,
                    stop,
                    slot,
                    cover=picture,
                    extra=extra,
                    tags=tags,
                )
            except TrackSkipped:
                target.unlink(missing_ok=True)
                report.track(track.number, "skipped", 0)
                continue
            except KedrError as exc:
                target.unlink(missing_ok=True)
                failures.append(str(exc))
                report.track(track.number, "error", 0, error=str(exc))
                continue
            finally:
                report.end_track()
            problem = verify_output(target, settings, track.duration_seconds)
            if problem:
                failures.append(f"Дорожка {track.number}: {problem}")
                report.track(track.number, "error", 100, str(target), error=problem)
                continue
            written.append(target)
            report.track(track.number, "done", 100, str(target))
        if not written and failures:
            raise KedrError(failures[-1])
        if stop.is_set():
            raise Cancelled()
        if written:
            album_dir, written = _finalize(
                staging, album_dir, written, picture, settings, report, stop, slot,
                disc, area, server_folder, plex,
            )
            published = True
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if not published:
            shutil.rmtree(staging, ignore_errors=True)
    report.phase("done", "Готово")
    return album_dir, written


def _finalize(
    staging: Path,
    album_dir: Path,
    written: list[Path],
    picture: Path | None,
    settings: EncodeSettings,
    report: Reporter,
    stop: threading.Event,
    slot: ProcSlot,
    disc: Disc,
    area: Area,
    server_folder: str,
    plex: PlexTarget | None,
) -> tuple[Path, list[Path]]:
    _write_cover_sidecar(staging, picture)
    report.phase("measure", "Считаю громкость")
    report.attach_spectrum(publish(staging, written, settings, stop, slot))
    if stop.is_set():
        raise Cancelled()
    final_dir = commit_folder(staging, album_dir.name)
    moved = [final_dir / path.name for path in written]
    report.relocate(staging, final_dir)
    report.committed(final_dir, moved)
    _place_server_copy(final_dir, server_folder, disc, area, report)
    publish_album(final_dir, _plex_without_shared_library(plex, server_folder), report)
    return final_dir, moved


def _convert_gapless(
    disc: Disc,
    area: Area,
    chosen: list[Track],
    album_dir: Path,
    extra: dict,
    picture: Path | None,
    settings: EncodeSettings,
    report: Reporter,
    stop: threading.Event,
    slot: ProcSlot,
    tags: dict | None,
    profile: str,
    plex: PlexTarget | None = None,
    server_folder: str = "",
) -> tuple[Path, list[Path]]:
    """Бесшовно: единый поток, затем нарезка по границам дорожек."""
    tracks = list(area.tracks)
    if not tracks:
        raise KedrError("Не выбрано ни одной дорожки.")
    destination_root = album_dir.parent
    staging = destination_root / f".kedr-tmp-{uuid.uuid4().hex}"
    work = destination_root / f".kedr-work-{uuid.uuid4().hex[:8]}"
    staging.mkdir()
    work.mkdir()
    report.bind_log(staging, profile)
    written: list[Path] = []
    failures: list[str] = []
    published = False
    try:
        source = _materialize_gapless(disc, area, tracks, work, report, stop, slot)
        if source.suffix.lower() == ".dsf":
            _relax_dsf_layout(source)
        tuned = replace(settings, lowpass=_fit_lowpass(settings.lowpass, source))
        master = work / "master.flac"
        report.phase("encode", f"Пишу {tuned.label}")
        _run_master(source, master, tuned, stop, slot)
        bounds = plan_sample_boundaries(tracks, tuned.rate, _probe_samples(master))
        if len(bounds) != len(tracks) + 1:
            raise KedrError("Бесшовный режим: не сходятся границы дорожек.")
        for index, track in enumerate(tracks):
            if stop.is_set():
                raise Cancelled()
            target = staging / track_filename(track.number, track.title, settings.suffix)
            metadata = metadata_for(disc, area, track, tuned, extra, tags)
            report.begin_track(track.number)
            report.track(track.number, "encoding", 0)
            try:
                _run_split(
                    master, target, tuned, metadata, bounds[index], bounds[index + 1],
                    track, picture, report, stop, slot,
                )
            except KedrError as exc:
                target.unlink(missing_ok=True)
                failures.append(str(exc))
                report.track(track.number, "error", 0, error=str(exc))
                continue
            finally:
                report.end_track()
            problem = verify_output(target, tuned, track.duration_seconds)
            if problem:
                failures.append(f"Дорожка {track.number}: {problem}")
                report.track(track.number, "error", 100, str(target), error=problem)
                continue
            written.append(target)
            report.track(track.number, "done", 100, str(target))
        if not written and failures:
            raise KedrError(failures[-1])
        if stop.is_set():
            raise Cancelled()
        if written:
            album_dir, written = _finalize(
                staging, album_dir, written, picture, tuned, report, stop, slot,
                disc, area, server_folder, plex,
            )
            published = True
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if not published:
            shutil.rmtree(staging, ignore_errors=True)
    report.phase("done", "Готово")
    return album_dir, written


def _materialize_gapless(
    disc: Disc,
    area: Area,
    tracks: list[Track],
    work: Path,
    report: Reporter,
    stop: threading.Event,
    slot: ProcSlot,
) -> Path:
    """Единый непрерывный DSD для бесшовного режима. Без тримминга границ."""
    if disc.track_files:
        report.phase("extract", "Склеиваю дорожки в один поток")
        sources = [_as_dsf(Path(disc.track_files[track.number]), work) for track in tracks]
        target = work / "album.dsf"
        concat_dsf(sources, target)
        return target
    if disc.kind != "iso":
        report.phase("extract", "DSD-файл уже извлечён")
        return resolve_source(disc.source)
    report.phase("extract", "Извлекаю единый поток из образа")
    for track in tracks:
        report.track(track.number, "extracting", 0)
    binary = sacd_extract_path()
    names = ",".join(str(track.number) for track in tracks)
    cmd = [str(binary), "-s", "-c", "-k", "-t", names, "-o", str(work), "-i", disc.source]
    cmd.append("-2" if area.mode == "stereo" else "-m")

    def on_line(line: str) -> None:
        total = _TOTAL.search(line)
        completed = _COMPLETED.search(line)
        if total:
            report.extract_percent(float(total.group(1)))
        elif completed:
            report.extract_percent(float(completed.group(1)))

    code, tail = run_piped(cmd, on_line, stop, slot, cwd=work)
    files = [path for path in work.rglob("*.dsf")]
    if not files:
        raise KedrError(_interesting_error(tail) or "sacd_extract не создал единый DSF.")
    report.extract_percent(100)
    return max(files, key=lambda item: item.stat().st_size)


def _as_dsf(path: Path, work: Path) -> Path:
    if path.suffix.lower() != ".dff":
        return path
    target = work / f"{path.stem}.dsf"
    remux_file(path, target)
    return target


def _probe_samples(path: Path) -> int:
    cmd = [
        str(ffprobe_path()),
        "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=sample_rate,duration",
        "-of", "json", str(path),
    ]
    try:
        completed = subprocess.run(cmd, check=False, capture_output=True, text=True, env=utf8_env(), timeout=30)
        payload = json.loads(completed.stdout or "{}")
        stream = (payload.get("streams") or [{}])[0]
        rate = int(stream.get("sample_rate") or 0)
        duration = float(stream.get("duration") or 0)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, TypeError, ValueError):
        return 0
    return int(round(rate * duration)) if rate > 0 and duration > 0 else 0


def _run_master(src: Path, master: Path, settings: EncodeSettings, stop: threading.Event, slot: ProcSlot) -> None:
    cmd = build_master_cmd(src, master, settings, ffmpeg_has_soxr())
    _run_cmd(cmd, master, lambda _line: None, stop, slot, lambda: False)


def _run_split(
    master: Path,
    target: Path,
    settings: EncodeSettings,
    metadata: dict[str, str],
    start_sample: int,
    end_sample: int,
    track: Track,
    cover: Path | None,
    report: Reporter,
    stop: threading.Event,
    slot: ProcSlot,
) -> None:
    duration = track.duration_seconds

    def on_line(line: str) -> None:
        match = _OUT_TIME.search(line)
        if not match or duration <= 0:
            return
        hours, minutes, seconds = match.groups()
        elapsed = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        report.track(track.number, "encoding", min(99, elapsed / duration * 100))

    cmd = build_split_cmd(master, target, settings, metadata, start_sample, end_sample, cover=cover)
    _run_cmd(cmd, target, on_line, stop, slot, lambda: False)


def preview(
    source: str,
    output_dir: str,
    settings: EncodeSettings,
    mode: str = "stereo",
    track_number: int = 1,
    reporter: Reporter | None = None,
    stop: threading.Event | None = None,
    slot: ProcSlot | None = None,
    *,
    cover: str = "",
    tags: dict | None = None,
    musicbrainz: bool = False,
) -> tuple[Path, list[Path]]:
    report = reporter or Reporter()
    stop = stop or threading.Event()
    slot = slot or ProcSlot()
    disc, area, chosen, album_dir, extra, picture = _prepare(
        source, output_dir, settings, mode, [track_number], stop, slot, cover, musicbrainz
    )
    track = chosen[0]
    settings = _resolve_channels(settings, area)
    report.track(track.number, "pending", 0)
    album_dir.mkdir(parents=True, exist_ok=True)
    work = album_dir.parent / f".kedr-work-{uuid.uuid4().hex[:8]}"
    work.mkdir(parents=True)
    try:
        sources = _materialize(disc, area, chosen, work, report, stop, slot, settings)
        src = sources[track.number]
        heard = src
        if src.suffix.lower() == ".dff":
            heard = work / "preview-source.dsf"
            remux_file(src, heard)
        elif src.suffix.lower() == ".dsf" and not settings.dsd:
            _relax_dsf_layout(src)
        slices = plan_slices(track.duration_seconds or 0, lambda target: _silence_near(heard, target, stop, slot))
        if not slices:
            raise KedrError("В дорожке нечего нарезать.")
        target = album_dir / preview_filename(track.number, track.title, settings.suffix)
        report.phase("encode", f"Пишу фрагмент {settings.label}")
        report.track(track.number, "encoding", 0)
        _encode_slices(
            src,
            target,
            disc,
            area,
            track,
            settings,
            slices,
            report,
            stop,
            slot,
            cover=picture,
            extra=extra,
            tags=tags,
        )
        span = sum(length for _start, length in slices)
        problem = verify_output(target, settings, span)
        if problem:
            raise KedrError(problem)
        report.track(track.number, "done", 100, str(target))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    report.phase("done", "Готово")
    return album_dir, [target]


def build_ffmpeg_cmd(
    src: Path,
    dst: Path,
    settings: EncodeSettings,
    metadata: dict[str, str],
    *,
    use_soxr: bool = True,
    cover: Path | None = None,
) -> list[str]:
    cmd = [str(ffmpeg_path()), "-y", "-hide_banner", "-i", str(src)]
    if cover is not None:
        cmd.extend(["-i", str(cover)])
    cmd.extend(["-map", "0:a:0"])
    if cover is not None:
        cmd.extend(["-map", "1:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic"])
    cmd.extend(["-af", _audio_filters(settings, use_soxr)])
    cmd.extend(_codec_args(settings))
    cmd.extend(["-map_metadata", "-1"])
    if settings.channels > 2:
        cmd.extend(["-metadata", f"WAVEFORMATEXTENSIBLE_CHANNEL_MASK={wave_mask(settings.layout)}"])
    for key, value in metadata.items():
        if value:
            cmd.extend(["-metadata", f"{key}={value.replace(chr(10), ' ')}"])
    cmd.extend(["-progress", "pipe:1", "-nostats", str(dst)])
    return cmd


def build_master_cmd(src: Path, dst: Path, settings: EncodeSettings, use_soxr: bool) -> list[str]:
    """Единый проход по альбому: децимация DSD, срез, ресемплинг и каналы один раз."""
    cmd = [
        str(ffmpeg_path()), "-y", "-hide_banner", "-i", str(src), "-map", "0:a:0",
        "-af", _audio_filters(settings, use_soxr),
    ]
    cmd.extend(_codec_args(settings))
    cmd.extend(["-map_metadata", "-1"])
    if settings.channels > 2:
        cmd.extend(["-metadata", f"WAVEFORMATEXTENSIBLE_CHANNEL_MASK={wave_mask(settings.layout)}"])
    cmd.extend(["-progress", "pipe:1", "-nostats", str(dst)])
    return cmd


def build_split_cmd(
    src: Path,
    dst: Path,
    settings: EncodeSettings,
    metadata: dict[str, str],
    start_sample: int,
    end_sample: int,
    *,
    cover: Path | None = None,
) -> list[str]:
    """Нарезка готового потока по сэмплам. Ресемплинг и каналы не повторяются."""
    cmd = [str(ffmpeg_path()), "-y", "-hide_banner", "-i", str(src)]
    if cover is not None:
        cmd.extend(["-i", str(cover)])
    cmd.extend(["-map", "0:a:0"])
    if cover is not None:
        cmd.extend(["-map", "1:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic"])
    trim = f"atrim=start_sample={start_sample}:end_sample={end_sample},asetpts=PTS-STARTPTS"
    cmd.extend(["-af", trim])
    cmd.extend(_codec_args(settings))
    cmd.extend(["-map_metadata", "-1"])
    if settings.channels > 2:
        cmd.extend(["-metadata", f"WAVEFORMATEXTENSIBLE_CHANNEL_MASK={wave_mask(settings.layout)}"])
    for key, value in metadata.items():
        if value:
            cmd.extend(["-metadata", f"{key}={value.replace(chr(10), ' ')}"])
    cmd.extend(["-progress", "pipe:1", "-nostats", str(dst)])
    return cmd


def _audio_filters(settings: EncodeSettings, use_soxr: bool) -> str:
    filters: list[str] = []
    if settings.lowpass:
        # f64: целочисленный биквад на 352,8 кГц в ffmpeg 9 иногда отвечает EINVAL.
        filters.append(f"lowpass=f={settings.lowpass}:poles=2:precision=f64")
    if use_soxr and ffmpeg_has_soxr():
        # precision=20 — верхний штатный режим SoX (VHQ). 28 даёт recipe 6, его Homebrew отвергает.
        resample = (
            "aresample="
            f"resampler=soxr:precision=20:osr={settings.rate}:dither_method=triangular"
        )
    else:
        resample = f"aresample=osr={settings.rate}:dither_method=triangular"
    filters.append(resample)
    if settings.channels > 2:
        filters.append(channelmap_filter(settings.channels, settings.layout))
    return ",".join(filters)


def _codec_args(settings: EncodeSettings) -> list[str]:
    if settings.format == "mp3":
        if not ffmpeg_has_lame():
            raise KedrError("В ffmpeg нет кодировщика LAME. На Mac: brew reinstall ffmpeg.")
        return ["-c:a", "libmp3lame", "-b:a", f"{settings.bitrate}k", "-id3v2_version", "3"]
    if settings.format == "opus":
        if not ffmpeg_has_opus():
            raise KedrError("В ffmpeg нет кодировщика Opus. На Mac: brew reinstall ffmpeg.")
        return ["-c:a", "libopus", "-b:a", f"{settings.bitrate}k"]
    if settings.format == "aac":
        if not ffmpeg_has_aac():
            raise KedrError("В ffmpeg нет кодировщика AAC.")
        return ["-c:a", "aac", "-b:a", f"{settings.bitrate}k", "-movflags", "+faststart"]
    args = ["-c:a", "flac", "-compression_level", str(settings.compression)]
    if settings.bits == 24:
        args.extend(["-sample_fmt:a", "s32", "-bits_per_raw_sample:a", "24"])
    else:
        args.extend(["-sample_fmt:a", "s16"])
    return args


def _output_dir(raw: str) -> Path:
    if not raw or not raw.strip():
        raise KedrError("Укажите папку, куда сохранить файлы.")
    path = Path(raw.strip()).expanduser().resolve()
    if path.exists() and not path.is_dir():
        raise KedrError("Папка назначения оказалась файлом.")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _select_tracks(area: Area, numbers: list[int] | None) -> list[Track]:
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
    return chosen


def _prepare(
    source: str,
    output_dir: str,
    settings: EncodeSettings,
    mode: str,
    track_numbers: list[int] | None,
    stop: threading.Event,
    slot: ProcSlot,
    cover: str,
    musicbrainz: bool,
) -> tuple[Disc, Area, list[Track], Path, dict, Path | None]:
    settings.validate()
    disc = probe(source, stop, slot)
    area = disc.area(mode) if disc.kind == "iso" else disc.areas[0]
    chosen = _select_tracks(area, track_numbers)
    if not chosen:
        raise KedrError("Не выбрано ни одной дорожки.")
    if settings.lossy and area.channels > 2:
        raise KedrError("MP3, Opus и AAC хранят только моно и стерео. Для многоканальной зоны выберите FLAC.")
    album_dir = _output_dir(output_dir) / album_dirname(disc, area)
    extra: dict = {}
    if musicbrainz:
        extra = lookup_release(disc.artist, disc.title)
    picture = _resolve_cover(disc, cover, str(extra.get("mbid") or "") if musicbrainz else "")
    return disc, area, chosen, album_dir, extra, picture


def _write_cover_sidecar(album_dir: Path, picture: Path | None) -> None:
    if picture is None or not picture.is_file():
        return
    dest = album_dir / "cover.jpg"
    if picture.resolve() == dest.resolve():
        return
    if picture.suffix.lower() in {".jpg", ".jpeg"}:
        shutil.copy2(picture, dest)
        return
    cmd = [str(ffmpeg_path()), "-y", "-hide_banner", "-i", str(picture), "-q:v", "2", str(dest)]
    try:
        completed = subprocess.run(cmd, check=False, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise KedrError("Не удалось записать cover.jpg.") from exc
    if completed.returncode != 0 or not dest.is_file():
        raise KedrError("Не удалось записать cover.jpg.")


def _plex_without_shared_library(plex: PlexTarget | None, server_folder: str) -> PlexTarget | None:
    if plex is None or not plex.library.strip() or not server_folder.strip():
        return plex
    library = Path(plex.library).expanduser()
    server = Path(server_folder).expanduser()
    try:
        same = library.resolve() == server.resolve()
    except OSError:
        same = library == server
    if not same:
        return plex
    return replace(plex, library="")


def _place_server_copy(album_dir: Path, server_folder: str, disc: Disc, area: Area, report: Reporter) -> None:
    if not server_folder or not server_folder.strip():
        return
    try:
        root = planned_root(server_folder, "Укажите папку сервера.")
        dest = root / artist_dirname(disc) / album_title(disc, area)
        if dest.resolve() == album_dir.resolve():
            report.phase("library", f"Папка сервера: {dest}")
            return
        placed = place_library_album(album_dir, dest)
        report.phase("library", f"Папка сервера: {placed}")
    except Exception as exc:
        report.phase("library", f"library: {type(exc).__name__}")


def _resolve_cover(disc: Disc, explicit: str, mbid: str) -> Path | None:
    if explicit.strip():
        path = Path(explicit.strip()).expanduser().resolve()
        if not path.is_file():
            raise KedrError(f"Обложка не найдена: {path}")
        if path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            raise KedrError("Обложка: JPEG или PNG.")
        return path
    found = local_cover(Path(disc.source))
    if found is not None:
        return found
    if mbid:
        return fetch_cover(mbid)
    return None


def _silence_near(src: Path, target: float, stop: threading.Event, slot: ProcSlot) -> list[float]:
    start = max(0.0, target - 1.2)
    cmd = [
        str(ffmpeg_path()),
        "-hide_banner",
        "-ss",
        f"{start:.3f}",
        "-t",
        "2.4",
        "-i",
        str(src),
        "-af",
        "silencedetect=noise=-40dB:d=0.12",
        "-f",
        "null",
        "-",
    ]
    try:
        _code, tail = run_piped(cmd, lambda _line: None, stop, slot)
    except Cancelled:
        raise
    except KedrError:
        return []
    marks: list[float] = []
    for line in tail:
        match = _SILENCE_END.search(line)
        if match:
            marks.append(start + float(match.group(1)))
    return marks


def _slice_graph(slices: list[tuple[float, float]], settings: EncodeSettings, use_soxr: bool) -> str:
    parts: list[str] = []
    labels: list[str] = []
    for index, (start, length) in enumerate(slices):
        end = start + length
        fade = min(0.015, length / 4)
        parts.append(
            f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:d={fade:.3f},afade=t=out:st={max(0.0, length - fade):.3f}:d={fade:.3f}[s{index}]"
        )
        labels.append(f"[s{index}]")
    parts.append(f"{''.join(labels)}concat=n={len(slices)}:v=0:a=1,{_audio_filters(settings, use_soxr)}[out]")
    return ";".join(parts)


def _preview_cmd(
    src: Path,
    dst: Path,
    settings: EncodeSettings,
    metadata: dict[str, str],
    graph: str,
    cover: Path | None,
) -> list[str]:
    cmd = [str(ffmpeg_path()), "-y", "-hide_banner", "-i", str(src)]
    if cover is not None:
        cmd.extend(["-i", str(cover)])
    cmd.extend(["-filter_complex", graph, "-map", "[out]"])
    if cover is not None:
        cmd.extend(["-map", "1:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic"])
    cmd.extend(_codec_args(settings))
    cmd.extend(["-map_metadata", "-1"])
    if settings.channels > 2:
        cmd.extend(["-metadata", f"WAVEFORMATEXTENSIBLE_CHANNEL_MASK={wave_mask(settings.layout)}"])
    for key, value in metadata.items():
        if value:
            cmd.extend(["-metadata", f"{key}={value.replace(chr(10), ' ')}"])
    cmd.extend(["-progress", "pipe:1", "-nostats", str(dst)])
    return cmd


def _materialize(
    disc: Disc,
    area: Area,
    tracks: list[Track],
    work: Path,
    report: Reporter,
    stop: threading.Event,
    slot: ProcSlot,
    settings: EncodeSettings,
) -> dict[int, Path]:
    if disc.track_files:
        report.phase("encode", "DSD-файлы уже извлечены")
        return {number: Path(path) for number, path in disc.track_files.items()}
    if disc.kind != "iso":
        report.phase("encode", "DSD-файл уже извлечён")
        return {tracks[0].number: resolve_source(disc.source)}

    report.phase("extract", "Извлекаю DSD из образа")
    for track in tracks:
        report.track(track.number, "extracting", 0)
    binary = sacd_extract_path()
    container = "-p" if settings.format == "dff" else "-s"
    suffix = ".dff" if settings.format == "dff" else ".dsf"
    cmd = [str(binary), container, "-c", "-o", str(work), "-i", disc.source]
    cmd.append("-2" if area.mode == "stereo" else "-m")
    if len(tracks) != len(area.tracks):
        cmd.extend(["-t", ",".join(str(track.number) for track in tracks)])

    def on_line(line: str) -> None:
        total = _TOTAL.search(line)
        completed = _COMPLETED.search(line)
        if total:
            report.extract_percent(float(total.group(1)))
        elif completed:
            report.extract_percent(float(completed.group(1)))

    code, tail = run_piped(cmd, on_line, stop, slot, cwd=work)
    files = [path for path in work.rglob("*") if path.suffix.lower() == suffix]
    if not files:
        missing = "sacd_extract не создал DFF." if suffix == ".dff" else "sacd_extract не создал DSF."
        detail = _interesting_error(tail) or missing
        raise KedrError(detail)
    if code not in (0, None) and len(files) < len(tracks):
        detail = _interesting_error(tail) or f"sacd_extract завершился с кодом {code}."
        raise KedrError(detail)

    by_number: dict[int, Path] = {}
    for path in files:
        match = _FILE_NUMBER.match(path.name)
        if match:
            by_number[int(match.group(1))] = path
    missing = [track.number for track in tracks if track.number not in by_number]
    if missing and len(files) == len(tracks):
        ordered = sorted(files, key=lambda item: item.name)
        by_number = {track.number: path for track, path in zip(tracks, ordered)}
        missing = []
    if missing:
        names = ", ".join(path.name for path in files[:8])
        kind = "DFF" if suffix == ".dff" else "DSF"
        raise KedrError(f"Не нашёл {kind} для дорожек {missing}. В папке: {names}.")
    report.extract_percent(100)
    return by_number


def _encode(
    src: Path,
    dst: Path,
    disc: Disc,
    area: Area,
    track: Track,
    settings: EncodeSettings,
    report: Reporter,
    stop: threading.Event,
    slot: ProcSlot,
    *,
    cover: Path | None = None,
    extra: dict | None = None,
    tags: dict | None = None,
) -> None:
    metadata = metadata_for(disc, area, track, settings, extra, tags)
    if settings.dsd:
        _write_dsd(src, dst, metadata, track.number, report, stop, cover)
        return
    ready = _pcm_source(src, dst)
    try:
        if ready.suffix.lower() == ".dsf":
            _relax_dsf_layout(ready)
        tuned = replace(settings, lowpass=_fit_lowpass(settings.lowpass, ready))
        _encode_with(ready, dst, tuned, metadata, track.duration_seconds, track.number, report, stop, slot, cover)
    finally:
        if ready != src:
            ready.unlink(missing_ok=True)


def _encode_slices(
    src: Path,
    dst: Path,
    disc: Disc,
    area: Area,
    track: Track,
    settings: EncodeSettings,
    slices: list[tuple[float, float]],
    report: Reporter,
    stop: threading.Event,
    slot: ProcSlot,
    *,
    cover: Path | None = None,
    extra: dict | None = None,
    tags: dict | None = None,
) -> None:
    metadata = metadata_for(disc, area, track, settings, extra, tags, preview=True)
    span = sum(length for _start, length in slices)
    if settings.dsd:
        _write_dsd(src, dst, metadata, track.number, report, stop, cover, slices=slices)
        return
    ready = _pcm_source(src, dst)
    try:
        tuned = replace(settings, lowpass=_fit_lowpass(settings.lowpass, ready))
        _encode_with(ready, dst, tuned, metadata, span, track.number, report, stop, slot, cover, slices=slices)
    finally:
        if ready != src:
            ready.unlink(missing_ok=True)


def _encode_with(
    src: Path,
    dst: Path,
    settings: EncodeSettings,
    metadata: dict[str, str],
    duration: float,
    number: int,
    report: Reporter,
    stop: threading.Event,
    slot: ProcSlot,
    cover: Path | None,
    slices: list[tuple[float, float]] | None = None,
) -> None:
    def on_line(line: str) -> None:
        match = _OUT_TIME.search(line)
        if not match or duration <= 0:
            return
        hours, minutes, seconds = match.groups()
        elapsed = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        report.track(number, "encoding", min(99, elapsed / duration * 100))

    use_soxr = ffmpeg_has_soxr()

    def command(soxr: bool, with_cover: bool) -> list[str]:
        picture = cover if with_cover else None
        if not slices:
            return build_ffmpeg_cmd(src, dst, settings, metadata, use_soxr=soxr, cover=picture)
        return _preview_cmd(src, dst, settings, metadata, _slice_graph(slices, settings, soxr), picture)

    def attempt(soxr: bool, with_cover: bool) -> None:
        try:
            _run_cmd(command(soxr, with_cover), dst, on_line, stop, slot, report.skipping_current)
        except Cancelled:
            raise
        except TrackSkipped:
            raise
        except KedrError as exc:
            raise KedrError(f"Дорожка {number}: {exc}") from exc

    plans: list[tuple[bool, bool]] = []
    if use_soxr:
        plans.append((True, cover is not None))
    plans.append((False, cover is not None))
    if cover is not None:
        plans.append((False, False))
    for index, (soxr, with_cover) in enumerate(plans):
        try:
            attempt(soxr, with_cover)
            return
        except (Cancelled, TrackSkipped):
            raise
        except KedrError:
            dst.unlink(missing_ok=True)
            if index == len(plans) - 1:
                raise


def _run_cmd(cmd: list[str], dst: Path, on_line, stop: threading.Event, slot: ProcSlot, halt) -> None:
    try:
        code, tail = run_piped(cmd, on_line, stop, slot, halt=halt)
    except (Cancelled, TrackSkipped):
        dst.unlink(missing_ok=True)
        raise
    if code != 0 or not dst.is_file() or dst.stat().st_size == 0:
        if dst.exists():
            dst.unlink()
        detail = _interesting_error(tail) or f"ffmpeg завершился с кодом {code}."
        raise KedrError(detail)


_NOISE = (
    "output not set to byte oriented",
    "output not set to wide",
    "program terminates",
)

# Последняя строка ffmpeg всегда «Conversion failed!». В ней нет причины.
_GENERIC = (
    "conversion failed",
    "error opening input file",
    "error opening output file",
    "error while opening encoder",
    "error initializing output stream",
    "error while filtering",
    "error reinitializing filters",
    "error while processing",
    "error during demuxing",
    "error during encoding",
    "error during decoding",
    "terminating thread with return code",
)

_CLUE = (
    "error",
    "invalid",
    "mismatch",
    "not found",
    "unrecognized",
    "cannot",
    "can't",
    "failed",
    "not possible",
    "out of range",
)

# Тип канала в DSF → число каналов, как его ждёт ffmpeg 7+.
_DSF_TYPE_CHANNELS = {1: 1, 2: 2, 3: 3, 4: 4, 5: 4, 6: 5, 7: 6}


def _interesting_error(tail: list[str]) -> str:
    specific: list[str] = []
    leftover: list[str] = []
    for line in tail:
        lowered = line.lower().strip()
        if not lowered or any(noise in lowered for noise in _NOISE):
            continue
        if lowered.startswith(("out_time", "bitrate=", "total_size=", "progress=", "speed=", "dup_frames=", "drop_frames=")):
            continue
        if any(generic in lowered for generic in _GENERIC):
            continue
        leftover.append(line)
        if any(clue in lowered for clue in _CLUE):
            specific.append(line)
    chosen = specific[-1] if specific else (leftover[-1] if leftover else "")
    return chosen[:240]


def _write_dsd(
    src: Path,
    dst: Path,
    metadata: dict[str, str],
    number: int,
    report: Reporter,
    stop: threading.Event,
    cover: Path | None,
    slices: list[tuple[float, float]] | None = None,
) -> None:
    if stop.is_set():
        raise Cancelled()
    if report.skipping_current():
        raise TrackSkipped()
    report.track(number, "encoding", 10)
    try:
        remux_file(src, dst, metadata, cover, slices)
    except KedrError as exc:
        dst.unlink(missing_ok=True)
        raise KedrError(f"Дорожка {number}: {exc}") from exc
    except OSError as exc:
        dst.unlink(missing_ok=True)
        raise KedrError(f"Дорожка {number}: не удалось записать DSD.") from exc
    report.track(number, "encoding", 99)


def _pcm_source(src: Path, dst: Path) -> Path:
    if src.suffix.lower() != ".dff":
        return src
    ready = dst.with_name(f".{dst.stem}.src.dsf")
    remux_file(src, ready)
    return ready


def _pcm_rate(path: Path) -> int | None:
    """Частота PCM, которую ffmpeg получит из DSD: частоту DSD делят на 8."""
    rate = dsd_rate(path)
    if rate is None:
        try:
            header = path.read_bytes()[:64]
        except OSError:
            return None
        if len(header) < 60 or not header.startswith(b"DSD "):
            return None
        rate = struct.unpack_from("<I", header, 56)[0]
    if rate < 16:
        return None
    return rate // 8


def _fit_lowpass(lowpass: int, src: Path) -> int:
    if lowpass <= 0:
        return 0
    rate = _pcm_rate(src)
    if not rate or lowpass < rate / 2:
        return lowpass
    fitted = rate // 2 - 1
    return fitted if fitted >= 1000 else 0


def _relax_dsf_layout(path: Path) -> None:
    """ffmpeg 9 не открывает DSF, если тип канала не сходится с их числом.

    sacd_extract так пишет часть многоканальных зон. Тип 0 значит «как в счётчике».
    """
    try:
        data = bytearray(path.read_bytes()[:80])
    except OSError:
        return
    if len(data) < 56 or data[:4] != b"DSD " or data[28:32] != b"fmt ":
        return
    channel_type, channels = struct.unpack_from("<II", data, 48)
    expected = _DSF_TYPE_CHANNELS.get(channel_type)
    if expected is None or expected == channels or channels <= 0:
        return
    struct.pack_into("<I", data, 48, 0)
    with path.open("r+b") as handle:
        handle.seek(48)
        handle.write(data[48:52])
