"""Бесшовный режим: единый поток и границы дорожек по стартам.

Границы берутся из Track_Start_Time_Code (start_seconds), а не из Duration.
Duration у sacd_extract урезана триммингом границ (audio_frame_trimming),
поэтому по ней границы в непрерывном потоке разъедутся.
"""

from __future__ import annotations

import struct
from pathlib import Path

from kedr.models import KedrError, Track

_DSF_BLOCK = 4096
_DSF_TYPES = {1: 1, 2: 2, 3: 3, 4: 4, 5: 6, 6: 7}
_HEADER = 92  # DSD-шапка (28) + fmt (64)


def plan_sample_boundaries(
    tracks: list[Track],
    rate: int,
    total_samples: int | None = None,
) -> list[int]:
    """N+1 границ в сэмплах для нарезки единого потока.

    Сначала пробуем Track_Start_Time_Code; если стартов нет — кумулятивные
    длительности. Последняя граница — конец потока (total_samples).
    """
    if not tracks:
        return []
    if _has_starts(tracks):
        starts = [int(round(track.start_seconds * rate)) for track in tracks]
        end = round((tracks[-1].start_seconds + tracks[-1].duration_seconds) * rate)
        bounds = starts + [int(end)]
    else:
        bounds = [0]
        acc = 0.0
        for track in tracks:
            acc += track.duration_seconds
            bounds.append(int(round(acc * rate)))
    final = int(total_samples) if total_samples and total_samples > 0 else bounds[-1]
    bounds = [max(0, min(int(value), final)) for value in bounds]
    bounds[0] = 0
    bounds[-1] = final
    return bounds


def _has_starts(tracks: list[Track]) -> bool:
    starts = [track.start_seconds for track in tracks]
    if starts[0] > 0.0005:
        return False
    return all(starts[index] < starts[index + 1] for index in range(len(starts) - 1))


def concat_dsf(sources: list[Path], target: Path) -> None:
    """Склеивает DSF-дорожки в один DSF с точными сэмплами.

    Паддинг последнего блока каждой дорожки срезается, чтобы между «треками»
    не оставалось нулевых битов. Читает и пишет потоково: в памяти один блок
    на канал, а не весь альбом.
    """
    infos = [_dsf_info(path) for path in sources]
    if not infos:
        raise KedrError("Склейка: нет файлов.")
    channels = infos[0]["channels"]
    sample_rate = infos[0]["sample_rate"]
    block = infos[0]["block"]
    for path, info in zip(sources, infos):
        if info["channels"] != channels:
            raise KedrError(f"Склейка: у «{path.name}» другое число каналов.")
        if info["block"] != block:
            raise KedrError(f"Склейка: у «{path.name}» другой размер блока.")
    total = sum(info["sample_count"] for info in infos)

    need_pc = (total + 7) // 8
    padded_pc = ((need_pc + block - 1) // block) * block
    payload_size = padded_pc * channels

    fmt_body = b"".join(
        (
            struct.pack("<I", 1),
            struct.pack("<I", 0),
            struct.pack("<I", _DSF_TYPES.get(channels, 0)),
            struct.pack("<I", channels),
            struct.pack("<I", sample_rate),
            struct.pack("<I", 1),
            struct.pack("<Q", total),
            struct.pack("<I", block),
            struct.pack("<I", 0),
        )
    )
    fmt_chunk = b"fmt " + struct.pack("<Q", 12 + len(fmt_body)) + fmt_body
    data_header = b"data" + struct.pack("<Q", 12 + payload_size)
    file_size = 28 + len(fmt_chunk) + len(data_header) + payload_size
    dsf_header = b"DSD " + struct.pack("<Q", 28) + struct.pack("<Q", file_size) + struct.pack("<Q", 0)

    group = block * channels
    buffers = [bytearray() for _ in range(channels)]
    with target.open("wb") as out:
        out.write(dsf_header + fmt_chunk + data_header)
        for path, info in zip(sources, infos):
            need = (info["sample_count"] + 7) // 8
            per = [bytearray() for _ in range(channels)]
            with path.open("rb") as fh:
                fh.seek(info["payload_at"])
                left = info["payload_size"]
                while left > 0:
                    chunk = fh.read(min(group, left))
                    if not chunk:
                        break
                    left -= len(chunk)
                    for channel in range(channels):
                        per[channel].extend(chunk[channel * block : (channel + 1) * block])
            for channel in range(channels):
                buffers[channel].extend(per[channel][:need])
            _drain(out, buffers, block)
        _flush(out, buffers, block)


def _drain(out, buffers: list[bytearray], block: int) -> None:
    while all(len(buf) >= block for buf in buffers):
        for buf in buffers:
            out.write(bytes(buf[:block]))
            del buf[:block]


def _flush(out, buffers: list[bytearray], block: int) -> None:
    if not buffers:
        return
    remainder = len(buffers[0]) % block
    if remainder:
        pad = block - remainder
        for buf in buffers:
            buf.extend(bytes(pad))
    while buffers and len(buffers[0]) > 0:
        for buf in buffers:
            out.write(bytes(buf[:block]))
            del buf[:block]


def _dsf_info(path: Path) -> dict:
    with path.open("rb") as fh:
        head = fh.read(_HEADER)
        if len(head) < _HEADER or head[:4] != b"DSD " or head[28:32] != b"fmt ":
            raise KedrError(f"Склейка: «{path.name}» не похож на DSF.")
        channels = struct.unpack_from("<I", head, 52)[0]
        sample_rate = struct.unpack_from("<I", head, 56)[0]
        sample_count = struct.unpack_from("<Q", head, 64)[0]
        block = struct.unpack_from("<I", head, 72)[0] or _DSF_BLOCK
        data_at = 28 + struct.unpack_from("<Q", head, 32)[0]
        fh.seek(data_at)
        data_header = fh.read(12)
    if len(data_header) < 12 or data_header[:4] != b"data":
        raise KedrError(f"Склейка: у «{path.name}» нет блока data.")
    payload_size = struct.unpack_from("<Q", data_header, 4)[0] - 12
    return {
        "channels": channels,
        "sample_rate": sample_rate,
        "sample_count": sample_count,
        "block": block,
        "payload_at": data_at + 12,
        "payload_size": max(0, payload_size),
    }
