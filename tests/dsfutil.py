"""Короткий DSF с синусом, чтобы проверять перевод в FLAC без SACD ISO.

По умолчанию стерео. Для многоканала задайте channels и (по желанию)
свои частоты по каналам — так проверяется порядок каналов на слух/анализом.
"""

from __future__ import annotations

import math
import struct
from pathlib import Path

DSD_RATE = 2_822_400
BLOCK = 4096
# Тип канала в DSF, как его пишет Кедр: 5 каналов -> 6, 6 -> 7.
_CHANNEL_TYPES = {1: 1, 2: 2, 3: 3, 4: 4, 5: 6, 6: 7}


def write_tone_dsf(
    path: Path,
    seconds: float = 0.3,
    frequency: float = 440.0,
    channels: int = 2,
    frequencies: list[float] | None = None,
) -> None:
    if channels not in _CHANNEL_TYPES:
        raise ValueError(f"Каналов от 1 до 6, а не {channels}.")
    count = int(DSD_RATE * seconds)
    count -= count % 8
    if frequencies is not None and len(frequencies) != channels:
        raise ValueError("Число частот не сходится с числом каналов.")
    planes = []
    for index in range(channels):
        tone = frequencies[index] if frequencies else frequency
        planes.append(_pad(_modulate(tone, count, 0.4 * index)))
    payload = bytearray()
    for offset in range(0, len(planes[0]), BLOCK):
        for plane in planes:
            payload += plane[offset : offset + BLOCK]

    def u32(value: int) -> bytes:
        return struct.pack("<I", value)

    def u64(value: int) -> bytes:
        return struct.pack("<Q", value)

    fmt_body = b"".join(
        (
            u32(1),
            u32(0),
            u32(_CHANNEL_TYPES[channels]),
            u32(channels),
            u32(DSD_RATE),
            u32(1),
            u64(count),
            u32(BLOCK),
            u32(0),
        )
    )
    fmt_chunk = b"fmt " + u64(12 + len(fmt_body)) + fmt_body
    data_chunk = b"data" + u64(12 + len(payload)) + payload
    body = b"DSD " + u64(28) + u64(0) + u64(0) + fmt_chunk + data_chunk
    body = b"DSD " + u64(28) + u64(len(body)) + u64(0) + fmt_chunk + data_chunk
    path.write_bytes(body)


def _modulate(frequency: float, count: int, phase: float) -> bytes:
    accumulator = 0.0
    step = 2 * math.pi * frequency / DSD_RATE
    out = bytearray(count // 8)
    for byte_index in range(count // 8):
        byte = 0
        for shift in range(8):
            sample = 0.45 * math.sin(step * (byte_index * 8 + shift) + phase)
            accumulator += sample
            if accumulator >= 0:
                byte |= 1 << (7 - shift)
                accumulator -= 1.0
            else:
                accumulator += 1.0
        out[byte_index] = byte
    return bytes(out)


def _pad(data: bytes) -> bytes:
    extra = len(data) % BLOCK
    if extra:
        data += bytes(BLOCK - extra)
    return data

