"""Публикация готового альбома на домашний сервер. Ошибка сервера не отменяет запись."""

from __future__ import annotations

import json
import shutil
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from kedr.models import DSD_FORMATS, OUTPUT_FORMATS, KedrError
from kedr.naming import plex_filename_from_local, split_album_dirname, unused_name

_AUDIO = {f".{suffix}" for suffix in OUTPUT_FORMATS} | {".m4a"}

_TIMEOUT = 5
_DEFAULT_URL = "http://127.0.0.1:32400"
_DEFAULT_HOST = "127.0.0.1"
_DEFAULT_PORT = 32400
PLEX_PCM_ERROR = "Для Plex нужен PCM-формат."


@dataclass(frozen=True)
class PlexCall:
    method: str
    url: str
    headers: dict[str, str]
    timeout: float

    def masked_headers(self) -> dict[str, str]:
        headers = dict(self.headers)
        token = headers.get("X-Plex-Token", "")
        headers["X-Plex-Token"] = mask_token(token)
        return headers

    def lines(self) -> list[str]:
        rows = [f"{self.method} {self.url}", "Заголовки:"]
        for key, value in self.masked_headers().items():
            rows.append(f"  {key}: {value}")
        rows.append(f"Таймаут: {self.timeout:g} с")
        rows.append("Запрос не отправлен.")
        return rows


@dataclass(frozen=True)
class PlexTarget:
    url: str = _DEFAULT_URL
    token: str = ""
    section: str = ""
    library: str = ""
    dry_run: bool = False
    enabled: bool = False


@dataclass(frozen=True)
class PublishPlan:
    source: Path
    dest: Path
    copy: bool
    url: str
    section: str
    dry_run: bool

    def summary(self) -> str:
        where = str(self.dest)
        action = "скопировать и обновить" if self.copy else "обновить"
        section = self.section or "музыкальная"
        mode = "проверка" if self.dry_run else action
        return f"Plex: {mode}, секция {section}, путь {where}"


def mask_token(token: str) -> str:
    cleaned = token.strip()
    if not cleaned:
        return "***"
    return f"***{cleaned[-6:]}"


def plex_endpoint(url: str) -> tuple[str, int]:
    raw = (url or _DEFAULT_URL).strip() or _DEFAULT_URL
    parsed = urllib.parse.urlparse(raw if "://" in raw else f"http://{raw}")
    host = parsed.hostname or _DEFAULT_HOST
    port = parsed.port or _DEFAULT_PORT
    return host, port


def plex_call(host: str, port: int, section_key: str, token: str) -> PlexCall:
    key = urllib.parse.quote(str(section_key).strip(), safe="")
    return PlexCall(
        method="GET",
        url=f"http://{host}:{int(port)}/library/sections/{key}/refresh",
        headers={"X-Plex-Token": token.strip()},
        timeout=float(_TIMEOUT),
    )


def list_plex_sections(host: str, port: int, token: str) -> list[dict[str, object]]:
    cleaned = (host or "").strip()
    if not cleaned:
        raise KedrError("Укажите хост Plex.")
    try:
        number = int(port)
    except (TypeError, ValueError) as exc:
        raise KedrError("Проверьте числа в настройках.") from exc
    if number <= 0:
        raise KedrError("Проверьте числа в настройках.")
    url = f"http://{cleaned}:{number}/library/sections"
    request = urllib.request.Request(
        url,
        headers={"X-Plex-Token": token.strip(), "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        raise KedrError(f"Plex ответил {code}.") from exc
    except Exception as exc:
        raise KedrError(_exception_name(exc)) from exc
    return _parse_sections(raw)


def _parse_sections(raw: bytes) -> list[dict[str, object]]:
    text = raw.decode("utf-8", errors="replace").strip()
    if text.startswith("{") or text.startswith("["):
        return _sections_from_json(text)
    return _sections_from_xml(raw)


def _sections_from_json(text: str) -> list[dict[str, object]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise KedrError("Plex вернул непонятный ответ.") from exc
    container = data.get("MediaContainer") if isinstance(data, dict) else None
    directories = []
    if isinstance(container, dict):
        directories = container.get("Directory") or []
    if isinstance(directories, dict):
        directories = [directories]
    if not isinstance(directories, list):
        return []
    rows: list[dict[str, object]] = []
    for item in directories:
        if not isinstance(item, dict):
            continue
        row = _section_row(item.get("title"), item.get("key"))
        if row is not None:
            rows.append(row)
    return rows


def _sections_from_xml(raw: bytes) -> list[dict[str, object]]:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise KedrError("Plex вернул непонятный ответ.") from exc
    rows: list[dict[str, object]] = []
    for node in root.findall("Directory"):
        row = _section_row(node.get("title"), node.get("key"))
        if row is not None:
            rows.append(row)
    return rows


def _section_row(title: object, key: object) -> dict[str, object] | None:
    name = str(title or "").strip()
    try:
        number = int(str(key).strip())
    except (TypeError, ValueError):
        return None
    if not name or number <= 0:
        return None
    return {"title": name, "key": number}


def notify_plex(host: str, port: int, section_key: str, token: str) -> str:
    call = plex_call(host, port, section_key, token)
    request = urllib.request.Request(call.url, headers=call.headers, method=call.method)
    try:
        with urllib.request.urlopen(request, timeout=call.timeout) as response:
            return str(response.status)
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        return str(code)
    except Exception as exc:
        return _exception_name(exc)


def _exception_name(exc: BaseException) -> str:
    reason = getattr(exc, "reason", None)
    if isinstance(reason, BaseException):
        return type(reason).__name__
    return type(exc).__name__


def require_plex_pcm(fmt: str, plex: PlexTarget | None) -> None:
    if plex is not None and plex.enabled and fmt in DSD_FORMATS:
        raise KedrError(PLEX_PCM_ERROR)


def target_from_payload(payload: dict | None) -> PlexTarget:
    data = payload if isinstance(payload, dict) else {}
    host = str(data.get("host") or "").strip()
    try:
        port = int(data.get("port") or _DEFAULT_PORT)
    except (TypeError, ValueError):
        port = _DEFAULT_PORT
    if host:
        url = f"http://{host}:{port}"
    else:
        url = str(data.get("url") or _DEFAULT_URL).strip() or _DEFAULT_URL
    return PlexTarget(
        url=url.rstrip("/"),
        token=str(data.get("token") or "").strip(),
        section=str(data.get("section") or "").strip(),
        library=str(data.get("library") or "").strip(),
        dry_run=bool(data.get("dry_run")),
        enabled=bool(data.get("enabled")),
    )


def publish_album(album_dir: Path, target: PlexTarget | None, report) -> None:
    if target is None or not target.enabled:
        return
    try:
        plan = plan_publish(album_dir, target)
        if plan.dry_run:
            report.phase("library", plan.summary())
            return
        _execute(plan, target, report)
    except Exception as exc:
        report.phase("library", type(exc).__name__)


def plan_publish(album_dir: Path, target: PlexTarget) -> PublishPlan:
    source = album_dir.expanduser().resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"нет папки альбома: {source}")
    library = Path(target.library).expanduser() if target.library else None
    dest = _library_dest(library, source) if library is not None else source
    copy = dest != source
    return PublishPlan(
        source=source,
        dest=dest,
        copy=copy,
        url=target.url or _DEFAULT_URL,
        section=target.section,
        dry_run=target.dry_run,
    )


def _execute(plan: PublishPlan, target: PlexTarget, report) -> None:
    if plan.copy:
        _place(plan.source, plan.dest)
    if not target.token or not plan.section:
        report.phase("library", "альбом на месте, рескан можно запустить в Plex")
        return
    host, port = plex_endpoint(plan.url)
    report.phase("library", notify_plex(host, port, plan.section, target.token))


def _library_dest(library: Path, album_dir: Path) -> Path:
    artist, album = split_album_dirname(album_dir.name)
    return (library / artist / album).resolve()


def commit_folder(staging: Path, name: str) -> Path:
    root = staging.parent
    while True:
        final = root / unused_name(root, name)
        try:
            staging.rename(final)
            return final
        except OSError:
            if staging.exists() and final.exists():
                continue
            raise


def place_library_album(source: Path, dest: Path) -> Path:
    parent = dest.parent
    parent.mkdir(parents=True, exist_ok=True)
    staging = parent / f".kedr-tmp-{uuid.uuid4().hex}"
    staging.mkdir()
    try:
        for child in source.iterdir():
            if not child.is_file():
                continue
            name = plex_filename_from_local(child.name) if child.suffix.lower() in _AUDIO else child.name
            shutil.copy2(child, staging / name)
        return commit_folder(staging, dest.name)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def _place(source: Path, dest: Path) -> None:
    place_library_album(source, dest)
