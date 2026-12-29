from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from kedr import __version__
from kedr.artwork import allowed
from kedr.check import dry_run
from kedr.dialogs import DialogUnavailable, choose, reveal
from kedr.jobs import JobStore, launch, launch_batch, launch_preview
from kedr.library import list_plex_sections, target_from_payload
from kedr.dsd import remux_file
from kedr.models import FORMAT_ERROR, OUTPUT_FORMATS, EncodeSettings, KedrError
from kedr.probe import describe, probe
from kedr.profiles import grouped
from kedr.shelf import estimate_shelf
from kedr.tools import ffmpeg_has_aac, ffmpeg_has_lame, ffmpeg_has_opus, ffmpeg_has_soxr, ffmpeg_path, ffprobe_path, find_tool, tool_version, utf8_env

WEB = Path(__file__).resolve().parent / "web"
LOCALE_DIR = Path(__file__).resolve().parents[1] / "docs" / "app-i18n"
LOCALE_SITE = "https://kedr-sacd.ru/app-i18n"
LOCALE_NAME = re.compile(r"^(index|[a-z]{2})\.json$")
FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/app.js": "app.js",
    "/spectrum.js": "spectrum.js",
    "/spectrum-worker.js": "spectrum-worker.js",
    "/i18n.js": "i18n.js",
    "/styles.css": "styles.css",
    "/favicon.svg": "favicon.svg",
    "/icon.png": "icon.png",
}
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def _sample_rate(path: Path) -> int:
    cmd = [
        str(ffprobe_path()),
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=sample_rate",
        "-of",
        "default=nw=1:nk=1",
        str(path),
    ]
    try:
        completed = subprocess.run(cmd, check=False, capture_output=True, text=True, env=utf8_env(), timeout=15)
        rate = int((completed.stdout or "0").strip() or "0")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return 0
    return rate if 8000 <= rate <= 384000 else 0


_RATES: dict[tuple[str, int], int] = {}
_LISTEN: dict[tuple[str, int], Path] = {}


def _cached_rate(path: Path) -> int:
    key = (str(path), path.stat().st_mtime_ns)
    if key not in _RATES:
        _RATES[key] = _sample_rate(path)
    return _RATES[key]


def _byte_span(header: str | None, total: int) -> tuple[int, int] | None:
    if not header:
        return None
    if total <= 0:
        raise ValueError(header)
    text = header.strip()
    if not text.lower().startswith("bytes="):
        raise ValueError(header)
    piece = text.split("=", 1)[1].split(",", 1)[0].strip()
    if "-" not in piece:
        raise ValueError(header)
    start_text, end_text = piece.split("-", 1)
    if start_text == "":
        suffix = int(end_text)
        if suffix <= 0:
            raise ValueError(header)
        return max(0, total - suffix), total - 1
    start = int(start_text)
    end = int(end_text) if end_text else total - 1
    if start < 0 or start >= total or end < start:
        raise ValueError(header)
    return start, min(end, total - 1)


class KedrServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], store: JobStore) -> None:
        self.store = store
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server: KedrServer

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in FILES:
            self._file(FILES[path])
            return
        if path.startswith("/app-i18n/"):
            self._locale(path.removeprefix("/app-i18n/"))
            return
        if path == "/api/health":
            self._json(200, health())
            return
        if path == "/api/artwork":
            self._artwork()
            return
        if path.startswith("/api/jobs/"):
            self._job_get(path)
            return
        self._json(404, {"error": "Нет такой страницы."})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            payload = self._body()
            if path == "/api/probe":
                disc = probe(str(payload.get("path", "")))
                self._json(200, describe(disc))
                return
            if path == "/api/open":
                self._json(200, _open(payload))
                return
            if path == "/api/convert":
                job = launch(self.server.store, **_convert_kwargs(payload))
                self._json(200, job.snapshot())
                return
            if path == "/api/check":
                self._json(200, dry_run(
                    str(payload.get("path", "")),
                    str(payload.get("output_dir", "")),
                    _settings(payload),
                    str(payload.get("mode") or "stereo"),
                    _tracks(payload.get("tracks")),
                    str(payload.get("server_folder") or ""),
                    str(payload.get("cover") or ""),
                ))
                return
            if path == "/api/batch":
                job = launch_batch(self.server.store, **_batch_kwargs(payload))
                self._json(200, job.snapshot())
                return
            if path == "/api/preview":
                numbers = _tracks(payload.get("tracks")) or []
                if len(numbers) != 1:
                    raise KedrError("Для фрагмента выберите одну дорожку.")
                job = launch_preview(
                    self.server.store,
                    str(payload.get("path", "")),
                    str(payload.get("output_dir", "")),
                    _settings(payload),
                    str(payload.get("mode") or "stereo"),
                    numbers[0],
                    cover=str(payload.get("cover") or ""),
                    tags=_tags(payload.get("tags")),
                    musicbrainz=bool(payload.get("musicbrainz")),
                )
                self._json(200, job.snapshot())
                return
            if path == "/api/plex/sections":
                try:
                    port = int(payload.get("port") or 32400)
                except (TypeError, ValueError) as exc:
                    raise KedrError("Проверьте числа в настройках.") from exc
                self._json(200, {
                    "sections": list_plex_sections(
                        str(payload.get("host") or ""),
                        port,
                        str(payload.get("token") or ""),
                    )
                })
                return
            if path == "/api/dialog":
                self._json(200, _dialog(str(payload.get("kind", "")), str(payload.get("locale") or "")))
                return
            if path == "/api/reveal":
                reveal(str(payload.get("path", "")))
                self._json(200, {"ok": True})
                return
            if path.startswith("/api/jobs/"):
                if self._job_post(path, payload):
                    return
        except KedrError as exc:
            self._json(400, {"error": str(exc)})
            return
        except (TypeError, ValueError):
            self._json(400, {"error": "Проверьте числа в настройках."})
            return
        except (BrokenPipeError, ConnectionResetError):
            return
        self._json(404, {"error": "Нет такого запроса."})

    def _job_post(self, path: str, payload: dict) -> bool:
        action = ""
        for name in ("cancel", "pause", "resume", "skip-album", "skip", "move"):
            if path.endswith(f"/{name}"):
                action = name
                break
        if not action:
            return False
        job_id = path.removeprefix("/api/jobs/")[: -(len(action) + 1)].strip("/")
        job = self.server.store.get(job_id)
        if job is None:
            self._json(404, {"error": "Задача не найдена."})
            return True
        if action == "cancel":
            job.cancel()
        elif action == "pause":
            job.set_paused(True)
        elif action == "resume":
            job.set_paused(False)
        elif action == "skip":
            job.request_skip(int(payload.get("number")))
        elif action == "skip-album":
            job.request_skip_album(int(payload.get("index")))
        else:
            job.move(int(payload.get("number")), int(payload.get("direction")))
        self._json(200, job.snapshot())
        return True

    def _job_get(self, path: str) -> None:
        parts = [part for part in path.removeprefix("/api/jobs/").split("/") if part]
        if len(parts) == 4 and parts[1] == "audio":
            self._audio(parts[0], parts[2], parts[3])
            return
        events = path.endswith("/events")
        job_id = path.removeprefix("/api/jobs/")
        if events:
            job_id = job_id.removesuffix("/events")
        job_id = job_id.strip("/")
        job = self.server.store.get(job_id)
        if job is None:
            self._json(404, {"error": "Задача не найдена."})
            return
        if not events:
            self._json(200, job.snapshot())
            return
        self._events(job)

    def _events(self, job) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        last = ""
        try:
            while True:
                payload = json.dumps(job.snapshot(), ensure_ascii=False)
                if payload != last:
                    self.wfile.write(f"data: {payload}\n\n".encode())
                    self.wfile.flush()
                    last = payload
                if job.snapshot()["status"] in {"done", "error", "cancelled"}:
                    break
                time.sleep(0.3)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def _artwork(self) -> None:
        query = parse_qs(urlparse(self.path).query)
        file = allowed((query.get("path") or [""])[0])
        if file is None:
            self._json(404, {"error": "Нет обложки."})
            return
        self._bytes(file.read_bytes(), TYPES.get(file.suffix.lower(), "application/octet-stream"))

    def _audio(self, job_id: str, album: str, number: str) -> None:
        job = self.server.store.get(job_id)
        file = None
        if job is not None:
            try:
                file = job.spectrum_file(int(album), int(number))
            except ValueError:
                file = None
        if file is None:
            self._json(404, {"error": "Спектра ещё нет."})
            return
        kind = {
            ".flac": "audio/flac",
            ".mp3": "audio/mpeg",
            ".opus": "audio/ogg",
            ".m4a": "audio/mp4",
            ".aac": "audio/aac",
            ".wav": "audio/wav",
        }
        try:
            playable = _listen_file(file)
        except KedrError as exc:
            self._json(500, {"error": str(exc)})
            return
        self._send_file(
            playable,
            kind.get(playable.suffix.lower(), "application/octet-stream"),
            {"X-Sample-Rate": str(_cached_rate(playable))},
        )

    def _send_file(self, path: Path, content_type: str, headers: dict | None = None) -> None:
        size = path.stat().st_size
        try:
            span = _byte_span(self.headers.get("Range"), size)
        except ValueError:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            return
        start, end = (0, max(0, size - 1)) if span is None else span
        length = 0 if size == 0 else end - start + 1
        self.send_response(200 if span is None else 206)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "private, max-age=86400")
        if span is not None and size:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if size == 0:
            return
        try:
            with path.open("rb") as handle:
                handle.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = handle.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def _bytes(self, data: bytes, content_type: str, headers: dict | None = None) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=86400")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _locale(self, name: str) -> None:
        if not LOCALE_NAME.fullmatch(name):
            self._json(404, {"error": "Нет такой страницы."})
            return
        local = LOCALE_DIR / name
        if local.is_file():
            data = local.read_bytes()
        else:
            try:
                with urllib.request.urlopen(f"{LOCALE_SITE}/{name}", timeout=8) as response:
                    data = response.read()
            except (urllib.error.URLError, TimeoutError, OSError):
                self._json(404, {"error": "Файл интерфейса не найден."})
                return
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _file(self, name: str) -> None:
        path = WEB / name
        if not path.is_file():
            self._json(404, {"error": "Файл интерфейса не найден."})
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(path.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length > 1_000_000:
            raise KedrError("Слишком большой запрос.")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise KedrError("Не удалось разобрать запрос.") from exc
        if not isinstance(payload, dict):
            raise KedrError("Не удалось разобрать запрос.")
        return payload

    def _json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("%s\n" % (fmt % args))


def health() -> dict:
    ffmpeg = find_tool("KEDR_FFMPEG", "ffmpeg")
    ffprobe = find_tool("KEDR_FFPROBE", "ffprobe")
    sacd = find_tool("KEDR_SACD_EXTRACT", "sacd_extract")
    if sys.platform == "darwin":
        hint = "Выполните scripts/install-macos.sh — скрипт поставит ffmpeg и соберёт sacd_extract."
    elif sys.platform == "win32":
        hint = "Выполните scripts/install-windows.ps1 — скрипт поставит ffmpeg и соберёт sacd_extract."
    else:
        hint = "Соберите extractor скриптом scripts/build-sacd-extract.sh и поставьте ffmpeg."
    return {
        "version": __version__,
        "platform": sys.platform,
        "hint": hint,
        "soxr": ffmpeg_has_soxr() if ffmpeg else False,
        "mp3": ffmpeg_has_lame() if ffmpeg else False,
        "opus": ffmpeg_has_opus() if ffmpeg else False,
        "aac": ffmpeg_has_aac() if ffmpeg else False,
        "profiles": grouped(),
        "ffmpeg": {
            "ok": ffmpeg is not None,
            "path": str(ffmpeg) if ffmpeg else "",
            "version": tool_version(ffmpeg) if ffmpeg else "",
        },
        "ffprobe": {"ok": ffprobe is not None, "path": str(ffprobe) if ffprobe else ""},
        "sacd_extract": {"ok": sacd is not None, "path": str(sacd) if sacd else ""},
    }


def _open(payload: dict) -> dict:
    raw = str(payload.get("path") or "")
    path = Path(raw.strip()).expanduser()
    if path.is_dir():
        return estimate_shelf(raw, _settings(payload), str(payload.get("output_dir") or ""))
    disc = probe(raw)
    return {"mode": "disc", "disc": describe(disc)}


def _batch_kwargs(payload: dict) -> dict:
    body = _convert_kwargs(payload)
    body.pop("mode", None)
    body.pop("track_numbers", None)
    return body


def _convert_kwargs(payload: dict) -> dict:
    return {
        "source": str(payload.get("path", "")),
        "output_dir": str(payload.get("output_dir", "")),
        "settings": _settings(payload),
        "mode": str(payload.get("mode") or "stereo"),
        "track_numbers": _tracks(payload.get("tracks")),
        "cover": str(payload.get("cover") or ""),
        "tags": _tags(payload.get("tags")),
        "musicbrainz": bool(payload.get("musicbrainz")),
        "profile": str(payload.get("profile") or ""),
        "plex": target_from_payload(payload.get("plex") if isinstance(payload.get("plex"), dict) else None),
        "server_folder": str(payload.get("server_folder") or ""),
    }


def _tags(value) -> dict | None:
    if not isinstance(value, dict):
        return None
    tags = {}
    if "artist" in value:
        tags["artist"] = str(value.get("artist") or "")
    if "album" in value:
        tags["album"] = str(value.get("album") or "")
    return tags or None


def _listen_file(path: Path) -> Path:
    suffix = path.suffix.lower()
    if suffix not in {".dsf", ".dff"}:
        return path
    key = (str(path), path.stat().st_mtime_ns)
    cached = _LISTEN.get(key)
    if cached is not None and cached.is_file():
        return cached
    folder = Path(tempfile.gettempdir()) / "kedr-listen"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{path.stem}-{key[1]}.flac"
    source = path
    temporary: Path | None = None
    if suffix == ".dff":
        temporary = folder / f"{path.stem}-{key[1]}.dsf"
        remux_file(path, temporary)
        source = temporary
    cmd = [
        str(ffmpeg_path()),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source),
        "-c:a",
        "flac",
        str(target),
    ]
    try:
        completed = subprocess.run(cmd, check=False, capture_output=True, env=utf8_env(), timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        target.unlink(missing_ok=True)
        raise KedrError("Не удалось подготовить DSD для прослушивания.") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    if completed.returncode != 0 or not target.is_file() or target.stat().st_size == 0:
        target.unlink(missing_ok=True)
        raise KedrError("Не удалось подготовить DSD для прослушивания.")
    _LISTEN[key] = target
    return target


def _settings(payload: dict) -> EncodeSettings:
    fmt = str(payload.get("format") or "flac")
    if fmt not in OUTPUT_FORMATS:
        raise KedrError(FORMAT_ERROR)
    rate = payload.get("rate")
    lowpass = payload.get("lowpass")
    if rate is None:
        rate = 44100 if fmt == "mp3" else 176400
    if lowpass is None:
        lowpass = 20000 if fmt == "mp3" else 40000
    return EncodeSettings(
        rate=int(rate),
        bits=int(payload.get("bits") or 24),
        lowpass=int(lowpass),
        compression=int(payload.get("compression") if payload.get("compression") is not None else 8),
        format=fmt,
        bitrate=int(payload.get("bitrate") or 320),
        surround=str(payload.get("surround") or "side"),
        layout=str(payload.get("layout") or ""),
        gapless=bool(payload.get("gapless")),
    )


def _tracks(value) -> list[int] | None:
    if not value:
        return None
    if not isinstance(value, list):
        raise KedrError("Список дорожек должен быть массивом номеров.")
    numbers = []
    for item in value:
        number = int(item)
        if number < 1:
            raise KedrError("Номера дорожек начинаются с 1.")
        numbers.append(number)
    return numbers


def _dialog(kind: str, locale: str) -> dict:
    try:
        path = choose(kind, locale if locale == "ru" else "en")
    except DialogUnavailable as exc:
        return {"unavailable": True, "message": str(exc)}
    if not path:
        return {"cancelled": True}
    return {"path": path}


def serve(port: int = 47631, open_browser: bool = False) -> None:
    try:
        server = KedrServer(("127.0.0.1", port), JobStore())
    except OSError as exc:
        print(f"Порт {port} занят. Кедр, возможно, уже открыт: http://127.0.0.1:{port}", file=sys.stderr)
        print(exc, file=sys.stderr)
        raise SystemExit(1) from exc
    url = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"Кедр слушает {url}", flush=True)
    if open_browser:
        threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено")
    finally:
        server.server_close()
