"""Теги дорожки. Сначала диск, потом MusicBrainz в пустые поля, потом правка человека."""

from __future__ import annotations

from pathlib import Path

from kedr.models import Area, Disc, EncodeSettings, Track

_COVER_NAMES = ("cover.jpg", "cover.jpeg", "cover.png", "folder.jpg", "folder.png", "front.jpg")


def local_cover(source: Path) -> Path | None:
    folder = source if source.is_dir() else source.parent
    if not folder.is_dir():
        return None
    rank = {name: index for index, name in enumerate(_COVER_NAMES)}
    found = [
        child
        for child in folder.iterdir()
        if child.is_file() and child.name.lower() in rank
    ]
    if not found:
        return None
    found.sort(key=lambda child: rank[child.name.lower()])
    return found[0]


def metadata_for(
    disc: Disc,
    area: Area,
    track: Track,
    settings: EncodeSettings,
    extra: dict | None = None,
    tags: dict | None = None,
    *,
    preview: bool = False,
) -> dict[str, str]:
    filled = dict(extra or {})
    origin = "SACD ISO" if disc.kind == "iso" else Path(disc.source).suffix.upper().lstrip(".") or "DSF"
    if settings.dsd:
        comment = f"{origin} → {settings.label}, Кедр"
    else:
        comment = f"{origin} → PCM {settings.label}, Кедр"
    if preview:
        comment = f"Kedr preview. {comment}"
    if filled.get("label"):
        comment = f"{comment}, {filled['label']}"
    meta = {
        "title": track.title or f"Дорожка {track.number}",
        "artist": track.performer or disc.artist,
        "albumartist": disc.artist,
        "album": disc.title,
        "track": f"{track.number}/{len(area.tracks)}",
        "date": disc.year,
        "genre": disc.genre,
        "composer": track.composer,
        "isrc": track.isrc,
        "comment": comment,
    }
    if not meta["date"] and filled.get("date"):
        meta["date"] = str(filled["date"])
    if not meta["genre"] and filled.get("genre"):
        meta["genre"] = str(filled["genre"])
    if not tags:
        return meta
    artist = tags.get("artist")
    album = tags.get("album")
    if isinstance(album, str):
        meta["album"] = album.strip()
    if isinstance(artist, str):
        cleaned = artist.strip()
        meta["albumartist"] = cleaned
        if not track.performer or track.performer == disc.artist:
            meta["artist"] = cleaned
    return meta
