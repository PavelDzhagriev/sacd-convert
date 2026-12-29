from __future__ import annotations

from dataclasses import dataclass, field


class KedrError(Exception):
    """Ошибка, которую можно показать человеку как есть."""


class Cancelled(KedrError):
    def __init__(self) -> None:
        super().__init__("Остановлено")


class TrackSkipped(Exception):
    """Текущую дорожку сняли с очереди, остальные продолжаются."""


@dataclass
class Track:
    number: int
    title: str = ""
    performer: str = ""
    composer: str = ""
    isrc: str = ""
    duration_seconds: float = 0.0
    start_seconds: float = 0.0

    def to_json(self) -> dict:
        return {
            "number": self.number,
            "title": self.title,
            "performer": self.performer,
            "composer": self.composer,
            "isrc": self.isrc,
            "duration_seconds": round(self.duration_seconds, 3),
            "start_seconds": round(self.start_seconds, 3),
        }


@dataclass
class Area:
    index: int
    mode: str
    label: str
    channels: int
    speaker: str = ""
    tracks: list[Track] = field(default_factory=list)

    @property
    def duration_seconds(self) -> float:
        return sum(track.duration_seconds for track in self.tracks)

    def to_json(self) -> dict:
        return {
            "index": self.index,
            "mode": self.mode,
            "label": self.label,
            "channels": self.channels,
            "speaker": self.speaker,
            "duration_seconds": round(self.duration_seconds, 3),
            "tracks": [track.to_json() for track in self.tracks],
        }


@dataclass
class Disc:
    source: str
    kind: str
    title: str = ""
    artist: str = ""
    genre: str = ""
    date: str = ""
    catalog: str = ""
    areas: list[Area] = field(default_factory=list)
    track_files: dict[int, str] = field(default_factory=dict)

    @property
    def year(self) -> str:
        head = self.date[:4]
        return head if len(head) == 4 and head.isdigit() else ""

    def area(self, mode: str) -> Area:
        for item in self.areas:
            if item.mode == mode:
                return item
        if mode == "stereo":
            raise KedrError("На этом диске нет стереофонической зоны.")
        raise KedrError("На этом диске нет многоканальной зоны.")

    def to_json(self) -> dict:
        return {
            "source": self.source,
            "kind": self.kind,
            "title": self.title,
            "artist": self.artist,
            "genre": self.genre,
            "date": self.date,
            "year": self.year,
            "catalog": self.catalog,
            "areas": [area.to_json() for area in self.areas],
        }


FLAC_RATES = (44100, 88200, 96000, 176400, 352800)
MULTI_RATES = (88200, 176400, 352800)
LOSSY_BITRATES = (128, 192, 256, 320)
LOSSY_FORMATS = ("mp3", "opus", "aac")
DSD_FORMATS = ("dsf", "dff")
OUTPUT_FORMATS = ("flac", "mp3", "opus", "aac", "dsf", "dff")
FORMAT_ERROR = "Формат: FLAC, MP3, Opus, AAC, DSF или DFF."


@dataclass
class EncodeSettings:
    rate: int = 176400
    bits: int = 24
    lowpass: int = 40000
    compression: int = 8
    format: str = "flac"
    bitrate: int = 320
    channels: int = 2
    layout: str = ""
    surround: str = "side"
    gapless: bool = False

    def validate(self) -> None:
        if self.format not in OUTPUT_FORMATS:
            raise KedrError(FORMAT_ERROR)
        if self.gapless:
            if self.lossy:
                raise KedrError("Бесшовный режим — только FLAC. У MP3, Opus и AAC своя пауза на старте дорожки.")
            if self.dsd:
                raise KedrError("Бесшовный режим только для PCM: исходный DSD копируется как есть, без склейки.")
        if self.channels not in (1, 2, 5, 6, 8):
            raise KedrError("Многоканальный вывод: 5.0, 5.1 или 7.1 — 2, 5, 6 или 8 каналов.")
        if self.channels > 2 and not self.dsd:
            if self.rate not in MULTI_RATES:
                raise KedrError("Для многоканала частота: 88,2, 176,4 или 352,8 кГц.")
        if self.format in DSD_FORMATS:
            return
        if self.format == "flac":
            if self.rate not in FLAC_RATES:
                raise KedrError("Для FLAC частота: 44,1, 88,2, 96, 176,4 или 352,8 кГц.")
            if self.bits not in (16, 24):
                raise KedrError("Разрядность FLAC: 16 или 24 бита.")
            if not 0 <= self.compression <= 8:
                raise KedrError("Сжатие FLAC — от 0 до 8.")
        elif self.format == "mp3":
            if self.rate not in (44100, 48000):
                raise KedrError("Для MP3 частота 44,1 или 48 кГц. Выше MPEG не хранит.")
            if self.bitrate not in LOSSY_BITRATES:
                raise KedrError("Битрейт MP3: 128, 192, 256 или 320 кбит/с.")
        elif self.format == "opus":
            if self.rate != 48000:
                raise KedrError("Для Opus частота 48 кГц.")
            if self.bitrate not in LOSSY_BITRATES:
                raise KedrError("Битрейт Opus: 128, 192, 256 или 320 кбит/с.")
        else:
            if self.rate not in (44100, 48000):
                raise KedrError("Для AAC частота 44,1 или 48 кГц.")
            if self.bitrate not in LOSSY_BITRATES:
                raise KedrError("Битрейт AAC: 128, 192, 256 или 320 кбит/с.")
        if self.lowpass < 0 or self.lowpass > 80000:
            raise KedrError("Частота среза должна быть от 0 до 80 кГц.")
        if self.lowpass and self.lowpass >= self.rate / 2:
            raise KedrError(
                "Срез выше частоты Найквиста для выбранной дискретизации. "
                "Уменьшите срез или поднимите частоту."
            )

    @property
    def lossy(self) -> bool:
        return self.format in LOSSY_FORMATS

    @property
    def dsd(self) -> bool:
        return self.format in DSD_FORMATS

    @property
    def suffix(self) -> str:
        return {"mp3": "mp3", "opus": "opus", "aac": "m4a", "dsf": "dsf", "dff": "dff"}.get(self.format, "flac")

    @property
    def label(self) -> str:
        return {"mp3": "MP3", "opus": "Opus", "aac": "AAC", "dsf": "DSF", "dff": "DFF"}.get(self.format, "FLAC")
