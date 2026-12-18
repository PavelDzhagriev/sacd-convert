from __future__ import annotations

import argparse
import signal
import sys
import threading
from pathlib import Path

from kedr import __version__
from kedr.check import dry_run
from kedr.jobs import Job, _run_shelf
from kedr.models import EncodeSettings, KedrError
from kedr.naming import format_duration
from kedr.pipeline import Reporter, convert, preview
from kedr.probe import describe, probe
from kedr.profiles import settings_for, variants
from kedr.server import health, serve
from kedr.shelf import discover, estimate_shelf
from kedr.tools import ProcSlot


class CliReporter(Reporter):
    def __init__(self, label: str = "FLAC") -> None:
        self._label = label
        self._extract = -1
        self._encode = ""

    def phase(self, phase: str, message: str) -> None:
        print(f"\n{message}", file=sys.stderr)

    def extract_percent(self, value: float) -> None:
        shown = int(value)
        if shown == self._extract:
            return
        self._extract = shown
        print(f"\rИзвлечение {shown:3d}%", end="", file=sys.stderr, flush=True)

    def track(self, number: int, status: str, percent: float | None = None, path: str | None = None) -> None:
        if status == "encoding" and percent is not None:
            label = f"{number}:{int(percent):3d}%"
            if label == self._encode:
                return
            self._encode = label
            print(f"\r{self._label}, дорожка {number}: {int(percent):3d}%", end="", file=sys.stderr, flush=True)
        elif status == "done" and path:
            print(f"\n{path}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command is None:
            serve(47631, False)
            return 0
        if args.command == "serve":
            serve(args.port, args.open)
            return 0
        if args.command == "info":
            return _info(args.source)
        if args.command == "tools":
            return _tools()
        if args.command == "convert":
            return _convert(args)
        if args.command == "check":
            return _check(args)
        if args.command == "batch":
            return _batch(args)
        if args.command == "preview":
            return _preview(args)
    except KedrError as exc:
        print(exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nОстановлено", file=sys.stderr)
        return 130
    print("Неизвестная команда.", file=sys.stderr)
    return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kedr",
        description="Кедр переводит SACD ISO и DSF в FLAC, MP3, Opus или AAC.",
    )
    parser.add_argument("--version", action="version", version=f"Кедр {__version__}")
    commands = parser.add_subparsers(dest="command")

    serve_cmd = commands.add_parser("serve", help="Локальное окно утилиты")
    serve_cmd.add_argument("--port", type=int, default=47631)
    serve_cmd.add_argument("--open", action="store_true", help="Открыть браузер")

    info = commands.add_parser("info", help="Показать оглавление")
    info.add_argument("source")

    profiles = [item["id"] for item in variants()]
    convert_cmd = commands.add_parser("convert", help="Преобразовать в FLAC, MP3, Opus или AAC")
    _convert_flags(convert_cmd, profiles)

    check_cmd = commands.add_parser("check", help="Оценить размер и проверить структуру, без записи")
    _convert_flags(check_cmd, profiles)

    batch_cmd = commands.add_parser("batch", help="Преобразовать все ISO и DSF в папке")
    _convert_flags(batch_cmd, profiles)

    preview_cmd = commands.add_parser("preview", help="30-секундный фрагмент одной дорожки")
    _convert_flags(preview_cmd, profiles)

    commands.add_parser("tools", help="Проверить ffmpeg и sacd_extract")
    return parser


def _info(source: str) -> int:
    disc = probe(source)
    payload = describe(disc)
    title = disc.title or "Без названия"
    artist = disc.artist or "Неизвестный исполнитель"
    print(f"{artist} — {title}")
    if disc.date or disc.catalog or disc.genre:
        print(" · ".join(part for part in (disc.date, disc.catalog, disc.genre) if part))
    for area in payload["areas"]:
        print(f"\n{area['label']} · {len(area['tracks'])} дор. · папка «{area['dirname']}»")
        for track in area["tracks"]:
            name = track["title"] or "Без названия"
            print(f"  {track['number']:02d}  {format_duration(track['duration_seconds']):>7}  {name}")
    return 0


def _convert_flags(command: argparse.ArgumentParser, profiles: list[str]) -> None:
    command.add_argument("source")
    command.add_argument("-o", "--output", required=True, help="Папка для альбома")
    command.add_argument("--format", choices=("flac", "mp3", "opus", "aac"), default=None)
    command.add_argument("--profile", choices=profiles, default="", help="hifi-96, hifi-cd, phone-opus, phone-aac, archive")
    command.add_argument("--mode", choices=("stereo", "multi"), default="stereo")
    command.add_argument("--tracks", default="", help="Номера через запятую, в порядке очереди: 3,1,2")
    command.add_argument("--rate", type=int, default=None, help="Гц")
    command.add_argument("--bits", type=int, default=None)
    command.add_argument("--lowpass", type=int, default=None, help="Гц, 0 — без среза")
    command.add_argument("--compression", type=int, default=None)
    command.add_argument("--bitrate", type=int, default=None, help="кбит/с для MP3, Opus и AAC")
    command.add_argument("--cover", default="", help="JPEG или PNG")
    command.add_argument("--musicbrainz", action="store_true", help="Дополнить пустые теги и обложку")


def _settings(args: argparse.Namespace) -> EncodeSettings:
    preset = settings_for(args.profile) if args.profile else None
    fmt = args.format or (preset.format if preset else "flac")
    if fmt in ("mp3", "aac"):
        default_rate, default_lowpass = 44100, 20000
    elif fmt == "opus":
        default_rate, default_lowpass = 48000, 20000
    else:
        default_rate, default_lowpass = 176400, 40000
    if preset and args.format is None:
        default_rate, default_lowpass = preset.rate, preset.lowpass
    return EncodeSettings(
        rate=args.rate if args.rate is not None else default_rate,
        bits=args.bits if args.bits is not None else (preset.bits if preset else 24),
        lowpass=args.lowpass if args.lowpass is not None else default_lowpass,
        compression=args.compression if args.compression is not None else (preset.compression if preset else 8),
        format=fmt,
        bitrate=args.bitrate if args.bitrate is not None else (preset.bitrate if preset else 320),
    )


def _numbers(raw: str) -> list[int] | None:
    if not raw.strip():
        return None
    return [int(part) for part in raw.split(",") if part.strip()]


def _convert(args: argparse.Namespace) -> int:
    numbers = _numbers(args.tracks)
    settings = _settings(args)
    stop = threading.Event()
    slot = ProcSlot()

    def interrupt(signum, frame) -> None:
        stop.set()
        slot.kill()

    signal.signal(signal.SIGINT, interrupt)
    folder, _files = convert(
        args.source,
        args.output,
        settings,
        mode=args.mode,
        track_numbers=numbers,
        reporter=CliReporter(settings.label),
        stop=stop,
        slot=slot,
        cover=args.cover,
        musicbrainz=args.musicbrainz,
        profile=args.profile,
    )
    print(f"\nГотово: {folder}")
    return 0


def _batch(args: argparse.Namespace) -> int:
    settings = _settings(args)
    albums = discover(args.source)
    report = estimate_shelf(args.source, settings, args.output)
    print(report["summary"])
    for warning in report["warnings"]:
        print(f"- {warning}")
    job = Job()
    job.kind = "batch"
    job.profile = args.profile
    job.seed_albums(albums)
    _run_shelf(job, albums, args.output, settings, args.cover, None, args.musicbrainz, args.profile)
    if job.status == "error":
        raise KedrError(job.error or job.message)
    print(f"\nГотово: {args.output}")
    return 0 if job.status == "done" else 1


def _check(args: argparse.Namespace) -> int:
    if Path(args.source).expanduser().is_dir():
        report = estimate_shelf(args.source, _settings(args), args.output)
    else:
        report = dry_run(args.source, args.output, _settings(args), args.mode, _numbers(args.tracks))
    print(report["summary"])
    for warning in report["warnings"]:
        print(f"- {warning}")
    return 0


def _preview(args: argparse.Namespace) -> int:
    numbers = _numbers(args.tracks) or [1]
    if len(numbers) != 1:
        raise KedrError("Для фрагмента укажите одну дорожку: --tracks 1")
    settings = _settings(args)
    stop = threading.Event()
    slot = ProcSlot()
    folder, _files = preview(
        args.source,
        args.output,
        settings,
        mode=args.mode,
        track_number=numbers[0],
        reporter=CliReporter(settings.label),
        stop=stop,
        slot=slot,
        cover=args.cover,
        musicbrainz=args.musicbrainz,
    )
    print(f"\nГотово: {folder}")
    return 0


def _tools() -> int:
    report = health()
    for name in ("ffmpeg", "sacd_extract"):
        item = report[name]
        state = "есть" if item["ok"] else "нет"
        extra = f"  {item['path']}" if item["ok"] else ""
        print(f"{name}: {state}{extra}")
    lame = "есть" if report["mp3"] else "нет"
    print(f"libmp3lame: {lame}")
    if not report["ffmpeg"]["ok"] or not report["sacd_extract"]["ok"]:
        print(report["hint"], file=sys.stderr)
        return 1
    return 0
