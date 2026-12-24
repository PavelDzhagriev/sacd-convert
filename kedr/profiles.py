"""Профили «куда слушать». Цифры совпадают с кнопками в окне."""

from __future__ import annotations

from kedr.models import EncodeSettings

# id, группа, format, rate, bits, bitrate, lowpass, compression
_ROWS = (
    ("hifi-96", "hifi", "flac", 96000, 24, 320, 40000, 8),
    ("hifi-cd", "hifi", "flac", 44100, 16, 320, 20000, 8),
    ("phone-opus", "phone", "opus", 48000, 16, 320, 20000, 5),
    ("phone-aac", "phone", "aac", 44100, 16, 256, 20000, 5),
    ("archive", "archive", "flac", 352800, 24, 320, 40000, 8),
    ("archive-dsf", "archive", "dsf", 352800, 24, 320, 0, 8),
    ("archive-dff", "archive", "dff", 352800, 24, 320, 0, 8),
)


def variants() -> list[dict]:
    items = []
    for ident, listen, fmt, rate, bits, bitrate, lowpass, compression in _ROWS:
        items.append(
            {
                "id": ident,
                "listen": listen,
                "format": fmt,
                "rate": rate,
                "bits": bits,
                "bitrate": bitrate,
                "lowpass": lowpass,
                "compression": compression,
            }
        )
    return items


def grouped() -> list[dict]:
    order = ("hifi", "phone", "archive")
    buckets: dict[str, list[dict]] = {key: [] for key in order}
    for item in variants():
        buckets[item["listen"]].append(item)
    return [{"id": key, "variants": buckets[key]} for key in order]


def settings_for(profile: str) -> EncodeSettings | None:
    for item in variants():
        if item["id"] != profile:
            continue
        return EncodeSettings(
            rate=item["rate"],
            bits=item["bits"],
            lowpass=item["lowpass"],
            compression=item["compression"],
            format=item["format"],
            bitrate=item["bitrate"],
        )
    return None
