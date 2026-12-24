"""Чтение и запись DSF и DFF. Сэмплы DSD не пересчитываются, меняется только контейнер."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from kedr.models import KedrError

_REV = bytes(int(f"{index:08b}"[::-1], 2) for index in range(256))
_DSF_BLOCK = 4096
_DSD64 = 2_822_400
_CHANNEL_IDS = {
    1: (b"C   ",),
    2: (b"SLFT", b"SRGT"),
    3: (b"SLFT", b"SRGT", b"C   "),
    4: (b"SLFT", b"SRGT", b"LS  ", b"RS  "),
    5: (b"MLFT", b"MRGT", b"C   ", b"LS  ", b"RS  "),
    6: (b"MLFT", b"MRGT", b"C   ", b"LFE ", b"LS  ", b"RS  "),
}
_DSF_TYPES = {1: 1, 2: 2, 3: 3, 4: 4, 5: 6, 6: 7}


@dataclass
class DsdTrack:
    sample_rate: int
    channels: int
    sample_count: int
    planar: list[bytes]

    @property
    def seconds(self) -> float:
        if self.sample_rate <= 0:
            return 0.0
        return self.sample_count / self.sample_rate


def read_dsd(path: Path) -> DsdTrack:
    suffix = path.suffix.lower()
    if suffix == ".dsf":
        return _read_dsf(path)
    if suffix == ".dff":
        return _read_dff(path)
    raise KedrError("Нужен файл DSF или DFF.")


def write_dsd(
    path: Path,
    track: DsdTrack,
    metadata: dict[str, str] | None = None,
    cover: Path | None = None,
) -> None:
    suffix = path.suffix.lower()
    tags = metadata or {}
    if suffix == ".dsf":
        _write_dsf(path, track, tags, cover)
        return
    if suffix == ".dff":
        _write_dff(path, track, tags, cover)
        return
    raise KedrError("Нужен файл DSF или DFF.")


def remux_file(
    source: Path,
    target: Path,
    metadata: dict[str, str] | None = None,
    cover: Path | None = None,
    slices: list[tuple[float, float]] | None = None,
) -> DsdTrack:
    track = read_dsd(source)
    if slices:
        track = concat_slices(track, slices)
    write_dsd(target, track, metadata, cover)
    return track


def concat_slices(track: DsdTrack, slices: list[tuple[float, float]]) -> DsdTrack:
    parts: list[list[bytes]] = [[] for _ in range(track.channels)]
    total = 0
    for start, length in slices:
        piece = slice_track(track, start, length)
        total += piece.sample_count
        for index, payload in enumerate(piece.planar):
            parts[index].append(payload)
    return DsdTrack(
        sample_rate=track.sample_rate,
        channels=track.channels,
        sample_count=total,
        planar=[b"".join(items) for items in parts],
    )


def slice_track(track: DsdTrack, start: float, length: float) -> DsdTrack:
    begin = _align_sample(int(max(0.0, start) * track.sample_rate), track.sample_count)
    end = _align_sample(int(max(0.0, start + length) * track.sample_rate), track.sample_count)
    if end <= begin:
        end = min(track.sample_count, begin + 8)
    left = begin // 8
    right = max(left + 1, (end + 7) // 8)
    planar = [payload[left:right] for payload in track.planar]
    count = min(end - begin, min(len(item) for item in planar) * 8)
    return DsdTrack(track.sample_rate, track.channels, count, planar)


def dsd_rate(path: Path) -> int | None:
    try:
        return read_dsd(path).sample_rate
    except (KedrError, OSError, struct.error):
        return None


def _align_sample(value: int, limit: int) -> int:
    clamped = max(0, min(limit, value))
    return clamped - (clamped % 8)


def _read_dsf(path: Path) -> DsdTrack:
    data = path.read_bytes()
    if len(data) < 92 or data[:4] != b"DSD " or data[28:32] != b"fmt ":
        raise KedrError("Файл не похож на DSF.")
    channels = struct.unpack_from("<I", data, 52)[0]
    sample_rate = struct.unpack_from("<I", data, 56)[0]
    sample_count = struct.unpack_from("<Q", data, 64)[0]
    block = struct.unpack_from("<I", data, 72)[0] or _DSF_BLOCK
    if channels < 1 or channels > 6 or sample_rate < 16 or sample_count <= 0:
        raise KedrError("Файл не похож на DSF.")
    data_at = 28 + struct.unpack_from("<Q", data, 32)[0]
    if data_at + 12 > len(data) or data[data_at : data_at + 4] != b"data":
        data_at = data.find(b"data", 80)
    if data_at < 0 or data_at + 12 > len(data):
        raise KedrError("В DSF нет звуковых данных.")
    payload_size = struct.unpack_from("<Q", data, data_at + 4)[0] - 12
    payload = data[data_at + 12 : data_at + 12 + max(0, payload_size)]
    planar = _deblock_dsf(payload, channels, block, sample_count)
    return DsdTrack(sample_rate, channels, sample_count, planar)


def _deblock_dsf(payload: bytes, channels: int, block: int, sample_count: int) -> list[bytes]:
    need = (sample_count + 7) // 8
    planes = [bytearray() for _ in range(channels)]
    step = block * channels
    if step <= 0:
        raise KedrError("Файл не похож на DSF.")
    for offset in range(0, len(payload), step):
        chunk = payload[offset : offset + step]
        for index in range(channels):
            start = index * block
            planes[index].extend(chunk[start : start + block])
    trimmed = [bytes(plane[:need]) for plane in planes]
    if any(len(plane) < need for plane in trimmed):
        raise KedrError("DSF короче, чем обещает счётчик сэмплов.")
    return trimmed


def _write_dsf(path: Path, track: DsdTrack, metadata: dict[str, str], cover: Path | None) -> None:
    block = _DSF_BLOCK
    planes = [_pad_block(item, block) for item in track.planar]
    payload = bytearray()
    for offset in range(0, len(planes[0]), block):
        for plane in planes:
            payload.extend(plane[offset : offset + block])
    fmt_body = b"".join(
        (
            struct.pack("<I", 1),
            struct.pack("<I", 0),
            struct.pack("<I", _DSF_TYPES.get(track.channels, 0)),
            struct.pack("<I", track.channels),
            struct.pack("<I", track.sample_rate),
            struct.pack("<I", 1),
            struct.pack("<Q", track.sample_count),
            struct.pack("<I", block),
            struct.pack("<I", 0),
        )
    )
    fmt_chunk = b"fmt " + struct.pack("<Q", 12 + len(fmt_body)) + fmt_body
    data_chunk = b"data" + struct.pack("<Q", 12 + len(payload)) + payload
    audio = fmt_chunk + data_chunk
    tag = _id3(metadata, cover)
    header_size = 28
    file_size = header_size + len(audio) + len(tag)
    meta_ptr = header_size + len(audio) if tag else 0
    header = b"DSD " + struct.pack("<Q", header_size) + struct.pack("<Q", file_size) + struct.pack("<Q", meta_ptr)
    path.write_bytes(header + audio + tag)


def _pad_block(data: bytes, block: int) -> bytes:
    extra = len(data) % block
    if extra:
        return data + bytes(block - extra)
    return data


def _read_dff(path: Path) -> DsdTrack:
    data = path.read_bytes()
    if len(data) < 16 or data[:4] != b"FRM8" or data[12:16] != b"DSD ":
        raise KedrError("Файл не похож на DFF.")
    sample_rate = 0
    channels = 0
    compression = b""
    sound = b""
    for ident, payload, size in _chunks(data, 16, len(data)):
        if ident == b"PROP":
            sample_rate, channels, compression = _read_prop(data, payload, size)
        elif ident == b"DSD ":
            sound = data[payload : payload + size]
        elif ident == b"DST ":
            raise KedrError("Этот DFF хранит DST. Нужен несжатый DSD.")
    if sample_rate < 16 or channels < 1 or channels > 6 or not sound:
        raise KedrError("Файл не похож на DFF.")
    if compression and compression != b"DSD ":
        raise KedrError("Этот DFF хранит DST. Нужен несжатый DSD.")
    usable = len(sound) - (len(sound) % channels)
    frames = usable // channels
    planar = []
    for index in range(channels):
        raw = sound[index:usable:channels]
        planar.append(raw.translate(_REV))
    return DsdTrack(sample_rate, channels, frames * 8, planar)


def _read_prop(data: bytes, payload: int, size: int) -> tuple[int, int, bytes]:
    end = payload + size
    if payload + 4 > end or data[payload : payload + 4] != b"SND ":
        raise KedrError("Файл не похож на DFF.")
    sample_rate = 0
    channels = 0
    compression = b""
    for ident, start, length in _chunks(data, payload + 4, end):
        if ident == b"FS  " and length >= 4:
            sample_rate = struct.unpack_from(">I", data, start)[0]
        elif ident == b"CHNL" and length >= 2:
            channels = struct.unpack_from(">H", data, start)[0]
        elif ident == b"CMPR" and length >= 4:
            compression = data[start : start + 4]
    return sample_rate, channels, compression


def _write_dff(path: Path, track: DsdTrack, metadata: dict[str, str], cover: Path | None) -> None:
    ids = _CHANNEL_IDS.get(track.channels)
    if ids is None:
        raise KedrError("В заголовке DSF странное число каналов.")
    frames = min(len(plane) for plane in track.planar)
    interleaved = bytearray(frames * track.channels)
    for index, plane in enumerate(track.planar):
        interleaved[index:: track.channels] = plane[:frames].translate(_REV)
    sound = bytes(interleaved)
    fver = _chunk(b"FVER", struct.pack(">I", 0x01050000))
    fs = _chunk(b"FS  ", struct.pack(">I", track.sample_rate or _DSD64))
    chnl = _chunk(b"CHNL", struct.pack(">H", track.channels) + b"".join(ids))
    name = b"not compressed"
    cmpr = _chunk(b"CMPR", b"DSD " + bytes([len(name)]) + name)
    prop = _chunk(b"PROP", b"SND " + fs + chnl + cmpr)
    dsd = _chunk(b"DSD ", sound)
    extra = _diin(metadata) + _id3_chunk(metadata, cover)
    body = b"DSD " + fver + prop + dsd + extra
    path.write_bytes(b"FRM8" + struct.pack(">Q", len(body)) + body)


def _diin(metadata: dict[str, str]) -> bytes:
    parts = []
    title = (metadata.get("title") or "").strip()
    artist = (metadata.get("artist") or metadata.get("albumartist") or "").strip()
    if title:
        parts.append(_text_chunk(b"DITI", title))
    if artist:
        parts.append(_text_chunk(b"DIAR", artist))
    if not parts:
        return b""
    return _chunk(b"DIIN", b"".join(parts))


def _text_chunk(ident: bytes, text: str) -> bytes:
    raw = text.encode("utf-8")
    return _chunk(ident, struct.pack(">I", len(raw)) + raw)


def _id3_chunk(metadata: dict[str, str], cover: Path | None) -> bytes:
    tag = _id3(metadata, cover)
    if not tag:
        return b""
    return _chunk(b"ID3 ", tag)


def _chunk(ident: bytes, payload: bytes) -> bytes:
    body = ident + struct.pack(">Q", len(payload)) + payload
    if len(payload) % 2:
        body += b"\x00"
    return body


def _chunks(data: bytes, start: int, end: int):
    offset = start
    limit = min(end, len(data))
    while offset + 12 <= limit:
        ident = data[offset : offset + 4]
        size = struct.unpack_from(">Q", data, offset + 4)[0]
        payload = offset + 12
        if payload + size > len(data):
            break
        yield ident, payload, size
        offset = payload + size + (size % 2)


def _id3(metadata: dict[str, str], cover: Path | None) -> bytes:
    frames = [
        _id3_text(b"TIT2", metadata.get("title")),
        _id3_text(b"TPE1", metadata.get("artist")),
        _id3_text(b"TPE2", metadata.get("albumartist")),
        _id3_text(b"TALB", metadata.get("album")),
        _id3_text(b"TRCK", metadata.get("track")),
        _id3_text(b"TYER", metadata.get("date")),
        _id3_text(b"TCON", metadata.get("genre")),
        _id3_text(b"TCOM", metadata.get("composer")),
        _id3_text(b"TSRC", metadata.get("isrc")),
        _id3_comment(metadata.get("comment")),
        _id3_cover(cover),
    ]
    body = b"".join(frame for frame in frames if frame)
    if not body:
        return b""
    return b"ID3" + b"\x03\x00\x00" + _syncsafe(len(body)) + body


def _id3_text(ident: bytes, value: str | None) -> bytes:
    text = (value or "").strip()
    if not text:
        return b""
    payload = b"\x01" + text.encode("utf-16")
    return ident + struct.pack(">I", len(payload)) + b"\x00\x00" + payload


def _id3_comment(value: str | None) -> bytes:
    text = (value or "").strip()
    if not text:
        return b""
    payload = b"\x01eng\x00\x00" + text.encode("utf-16")
    return b"COMM" + struct.pack(">I", len(payload)) + b"\x00\x00" + payload


def _id3_cover(cover: Path | None) -> bytes:
    if cover is None or not cover.is_file():
        return b""
    suffix = cover.suffix.lower()
    mime = b"image/png" if suffix == ".png" else b"image/jpeg"
    picture = cover.read_bytes()
    if not picture:
        return b""
    payload = b"\x00" + mime + b"\x00\x03\x00" + picture
    return b"APIC" + struct.pack(">I", len(payload)) + b"\x00\x00" + payload


def _syncsafe(size: int) -> bytes:
    return bytes(((size >> 21) & 0x7F, (size >> 14) & 0x7F, (size >> 7) & 0x7F, size & 0x7F))
