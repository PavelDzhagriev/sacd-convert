"""Раскладки каналов: имена для ffmpeg, маски WAVE и порядок как у FLAC.

Один источник правды о многоканале. Стерео и моно этот модуль не меняет:
маски и фильтры применяются только при channels > 2.
"""

from __future__ import annotations

from kedr.models import KedrError

# Биты WAVEFORMATEXTENSIBLE: канал -> маска. Сторожит тест на переиспользование.
WAVE_BITS = {
    "FL": 0x1,
    "FR": 0x2,
    "FC": 0x4,
    "LFE": 0x8,
    "BL": 0x10,
    "BR": 0x20,
    "FLC": 0x40,
    "FRC": 0x80,
    "BC": 0x100,
    "SL": 0x200,
    "SR": 0x400,
}

# Раскладка -> (имя для ffmpeg, порядок каналов в потоке FLAC).
LAYOUTS = {
    "mono": ("mono", ["FC"]),
    "stereo": ("stereo", ["FL", "FR"]),
    "5.0(side)": ("5.0(side)", ["FL", "FR", "FC", "SL", "SR"]),
    "5.0": ("5.0", ["FL", "FR", "FC", "BL", "BR"]),
    "5.1(side)": ("5.1(side)", ["FL", "FR", "FC", "LFE", "SL", "SR"]),
    "5.1": ("5.1", ["FL", "FR", "FC", "LFE", "BL", "BR"]),
    "7.1": ("7.1", ["FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR"]),
}

# Surround по умолчанию. «side» — 5.1(side)/5.0(side), «back» — 5.1/5.0.
DEFAULT_SURROUND = "side"

# Физический смысл канала по позиции во входном потоке (после sacd_extract).
# Surround обозначен родовой ролью SUR_L/SUR_R: side<->back это перемаркировка,
# а не перестановка, поэтому позиции для обоих вариантов совпадают.
EXTRACT_ORDER = {
    5: ["FL", "FR", "FC", "SUR_L", "SUR_R"],
    6: ["FL", "FR", "FC", "LFE", "SUR_L", "SUR_R"],
    8: ["FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR"],
}

# Роль канала по позиции в целевой раскладке (side и back сведены к одним ролям).
_TARGET_ROLE = {
    "mono": ["FC"],
    "stereo": ["FL", "FR"],
    "5.0(side)": ["FL", "FR", "FC", "SUR_L", "SUR_R"],
    "5.0": ["FL", "FR", "FC", "SUR_L", "SUR_R"],
    "5.1(side)": ["FL", "FR", "FC", "LFE", "SUR_L", "SUR_R"],
    "5.1": ["FL", "FR", "FC", "LFE", "SUR_L", "SUR_R"],
    "7.1": ["FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR"],
}


def ffmpeg_layout(layout: str) -> str:
    """Имя раскладки для ffmpeg (channelmap=channel_layout=...)."""
    entry = LAYOUTS.get(layout)
    if entry is None:
        raise KedrError(f"Не знаю раскладку «{layout}».")
    return entry[0]


def channel_order(layout: str) -> list[str]:
    """Порядок каналов в потоке FLAC для раскладки."""
    entry = LAYOUTS.get(layout)
    if entry is None:
        raise KedrError(f"Не знаю раскладку «{layout}».")
    return list(entry[1])


def wave_mask(layout: str) -> str:
    """Маска WAVEFORMATEXTENSIBLE, например 5.1(side) -> 0x60f."""
    mask = 0
    for name in channel_order(layout):
        mask |= WAVE_BITS[name]
    return f"0x{mask:x}"


def surround_variant(layout: str, surround: str) -> str:
    """Переключение side<->back без перестановки каналов.

    Для 5.1/5.0 меняем только имя раскладки. Прочие раскладки не трогаем.
    """
    back = (surround or "").strip().lower() == "back"
    if layout in {"5.1(side)", "5.1"}:
        return "5.1" if back else "5.1(side)"
    if layout in {"5.0(side)", "5.0"}:
        return "5.0" if back else "5.0(side)"
    return layout


def default_layout(channels: int, surround: str = DEFAULT_SURROUND) -> str:
    """Раскладка по числу каналов. 7.1 не зависит от surround."""
    if channels <= 1:
        return "mono"
    if channels == 2:
        return "stereo"
    if channels == 5:
        return "5.0" if (surround or "").strip().lower() == "back" else "5.0(side)"
    if channels == 6:
        return "5.1" if (surround or "").strip().lower() == "back" else "5.1(side)"
    if channels == 8:
        return "7.1"
    raise KedrError(f"Пока не умею раскладывать {channels} каналов в FLAC.")


def resolve_layout(channels: int, layout: str | None, surround: str | None) -> str:
    """Приоритет: явный layout перекрывает surround; пустое -> default_layout."""
    text = (layout or "").strip()
    if text:
        return text
    return default_layout(channels, (surround or "").strip() or DEFAULT_SURROUND)


def channel_map(channels: int, layout: str) -> list[tuple[int, int]]:
    """Пары (входной индекс, выходной индекс) для channelmap.

    При совпадающих ролях получается identity: side/back только перемаркировка.
    """
    source = EXTRACT_ORDER.get(channels)
    target = _TARGET_ROLE.get(layout)
    if source is None or target is None or len(source) != channels:
        return [(index, index) for index in range(channels)]
    index_of = {role: pos for pos, role in enumerate(source)}
    pairs: list[tuple[int, int]] = []
    for out, role in enumerate(target):
        src = index_of.get(role)
        if src is not None:
            pairs.append((src, out))
    return pairs


def channelmap_filter(channels: int, layout: str) -> str:
    """Фильтр переназначения каналов и раскладки.

    Пары идут через «|», чтобы не путать запятую фильтрграфа с разделителем map.
    Имя раскладки в кавычках: 5.1(side) содержит скобки.
    """
    pairs = "|".join(f"{src}-{dst}" for src, dst in channel_map(channels, layout))
    return f"channelmap=channel_layout='{ffmpeg_layout(layout)}':map={pairs}"
