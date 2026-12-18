"""MusicBrainz и Cover Art Archive. Ответ кэшируется, сеть необязательна."""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from kedr import __version__

_AGENT = f"Kedr/{__version__} ( https://github.com/PavelDzhagriev/sacd-convert )"
_TIMEOUT = 8


def cache_dir() -> Path:
    path = Path.home() / ".cache" / "kedr"
    path.mkdir(parents=True, exist_ok=True)
    return path


def parse_search(payload: dict) -> dict:
    releases = payload.get("releases") or []
    if not releases or not isinstance(releases[0], dict):
        return {}
    release = releases[0]
    date = str(release.get("date") or "")
    return {
        "mbid": str(release.get("id") or ""),
        "date": date[:4] if len(date) >= 4 and date[:4].isdigit() else "",
        "genre": "",
        "label": "",
    }


def parse_detail(payload: dict) -> dict:
    date = str(payload.get("date") or "")
    genres = payload.get("genres") or []
    genre = ""
    if genres and isinstance(genres[0], dict):
        genre = str(genres[0].get("name") or "")
    labels = payload.get("label-info") or []
    label = ""
    if labels and isinstance(labels[0], dict):
        label = str((labels[0].get("label") or {}).get("name") or "")
    return {
        "mbid": str(payload.get("id") or ""),
        "date": date[:4] if len(date) >= 4 and date[:4].isdigit() else "",
        "genre": genre,
        "label": label,
    }


def lookup_release(artist: str, album: str) -> dict:
    artist = artist.strip()
    album = album.strip()
    if not artist or not album:
        return {}
    key = hashlib.sha1(f"{artist.casefold()}\n{album.casefold()}".encode()).hexdigest()
    path = cache_dir() / "musicbrainz" / f"{key}.json"
    cached = _read(path)
    if cached is not None:
        return cached
    query = f'release:"{album}" AND artist:"{artist}"'
    found = parse_search(_get_json("https://musicbrainz.org/ws/2/release/", {"query": query, "fmt": "json", "limit": "1"}))
    if found.get("mbid"):
        detail = parse_detail(
            _get_json(
                f"https://musicbrainz.org/ws/2/release/{found['mbid']}",
                {"inc": "genres+labels", "fmt": "json"},
            )
        )
        if detail.get("mbid"):
            found["date"] = detail.get("date") or found.get("date") or ""
            found["genre"] = detail.get("genre") or ""
            found["label"] = detail.get("label") or ""
    if found:
        _write(path, found)
    return found


def fetch_cover(mbid: str) -> Path | None:
    if not mbid:
        return None
    target = cache_dir() / "covers" / f"{mbid}.jpg"
    if target.is_file() and target.stat().st_size > 32:
        return target
    url = f"https://coverartarchive.org/release/{urllib.parse.quote(mbid)}/front-500"
    data = _get_bytes(url)
    if not data or len(data) < 32:
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".jpg.tmp")
    temporary.write_bytes(data)
    temporary.replace(target)
    return target


def _read(path: Path) -> dict | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _write(path: Path, payload: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    except OSError:
        return


def _get_json(url: str, query: dict) -> dict:
    target = url if not query else url + "?" + urllib.parse.urlencode(query)
    raw = _get_bytes(target)
    if not raw:
        return {}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _get_bytes(url: str) -> bytes | None:
    request = urllib.request.Request(url, headers={"User-Agent": _AGENT, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
            return response.read(4_000_000)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
