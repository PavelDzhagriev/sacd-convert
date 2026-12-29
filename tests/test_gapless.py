import array
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from kedr.dsd import DsdTrack, read_dsd, write_dsd
from kedr.gapless import concat_dsf, plan_sample_boundaries
from kedr.models import Area, Disc, EncodeSettings, KedrError, Track
from kedr.pipeline import build_master_cmd, build_split_cmd, convert_loaded
from tests.dsfutil import DSD_RATE, write_tone_dsf


class BoundaryTests(unittest.TestCase):
    def test_boundaries_use_start_timecode(self) -> None:
        tracks = [
            Track(number=1, start_seconds=0.0, duration_seconds=10.0),
            Track(number=2, start_seconds=10.0, duration_seconds=5.0),
            Track(number=3, start_seconds=15.0, duration_seconds=5.0),
        ]
        bounds = plan_sample_boundaries(tracks, 88200, total_samples=1764000)
        self.assertEqual(bounds, [0, 882000, 1323000, 1764000])

    def test_boundaries_fallback_to_durations(self) -> None:
        tracks = [Track(number=1, duration_seconds=10.0), Track(number=2, duration_seconds=6.0)]
        self.assertEqual(plan_sample_boundaries(tracks, 1000), [0, 10000, 16000])

    def test_boundaries_clamp_to_total(self) -> None:
        tracks = [Track(number=1, start_seconds=0.0, duration_seconds=10.0)]
        self.assertEqual(plan_sample_boundaries(tracks, 1000, total_samples=500), [0, 500])

    def test_single_track(self) -> None:
        tracks = [Track(number=1, start_seconds=0.0, duration_seconds=2.0)]
        self.assertEqual(plan_sample_boundaries(tracks, 1000, total_samples=1500), [0, 1500])


class ConcatTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_concat_rejoins_exact_samples(self) -> None:
        whole = self.root / "whole.dsf"
        write_tone_dsf(whole, seconds=0.3, channels=2, frequency=440)
        track = read_dsd(whole)
        planes = track.planar
        length = len(planes[0])
        cuts = [0, length // 3, 2 * length // 3, length]
        parts: list[Path] = []
        for index in range(3):
            segment = [plane[cuts[index] : cuts[index + 1]] for plane in planes]
            piece = DsdTrack(track.sample_rate, track.channels, (cuts[index + 1] - cuts[index]) * 8, segment)
            path = self.root / f"part{index}.dsf"
            write_dsd(path, piece)
            parts.append(path)
        joined = self.root / "joined.dsf"
        concat_dsf(parts, joined)
        merged = read_dsd(joined)
        self.assertEqual(merged.channels, track.channels)
        self.assertEqual(merged.sample_rate, track.sample_rate)
        self.assertEqual(merged.sample_count, track.sample_count)
        self.assertEqual(merged.planar, planes)

    def test_concat_single_track(self) -> None:
        whole = self.root / "one.dsf"
        write_tone_dsf(whole, seconds=0.2, channels=2, frequency=300)
        joined = self.root / "one-joined.dsf"
        concat_dsf([whole], joined)
        self.assertEqual(read_dsd(joined).planar, read_dsd(whole).planar)

    def test_concat_multichannel(self) -> None:
        whole = self.root / "multi.dsf"
        write_tone_dsf(whole, seconds=0.2, channels=6, frequency=440)
        track = read_dsd(whole)
        length = len(track.planar[0])
        half = length // 2
        pieces = []
        for index, (a, b) in enumerate([(0, half), (half, length)]):
            segment = [plane[a:b] for plane in track.planar]
            path = self.root / f"m{index}.dsf"
            write_dsd(path, DsdTrack(track.sample_rate, 6, (b - a) * 8, segment))
            pieces.append(path)
        joined = self.root / "multi-joined.dsf"
        concat_dsf(pieces, joined)
        self.assertEqual(read_dsd(joined).planar, track.planar)


class ValidateTests(unittest.TestCase):
    def test_gapless_allows_flac(self) -> None:
        EncodeSettings(gapless=True).validate()

    def test_gapless_rejects_lossy(self) -> None:
        with self.assertRaises(KedrError):
            EncodeSettings(gapless=True, format="mp3", rate=44100, lowpass=20000).validate()

    def test_gapless_rejects_dsd(self) -> None:
        with self.assertRaises(KedrError):
            EncodeSettings(gapless=True, format="dsf").validate()


class GaplessConvertTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _slices(self, count: int, seconds: float = 0.3) -> tuple[Path, list[Path]]:
        whole = self.root / "whole.dsf"
        write_tone_dsf(whole, seconds=seconds, channels=2, frequency=440)
        track = read_dsd(whole)
        length = len(track.planar[0])
        cuts = [round(length * index / count) for index in range(count + 1)]
        paths: list[Path] = []
        for index in range(count):
            segment = [plane[cuts[index] : cuts[index + 1]] for plane in track.planar]
            piece = DsdTrack(track.sample_rate, track.channels, (cuts[index + 1] - cuts[index]) * 8, segment)
            path = self.root / f"track{index + 1}.dsf"
            write_dsd(path, piece)
            paths.append(path)
        return whole, paths

    def _disc(self, whole: Path, paths: list[Path]) -> Disc:
        cumulative = 0
        tracks = []
        for index, path in enumerate(paths):
            count = read_dsd(path).sample_count
            tracks.append(
                Track(
                    number=index + 1,
                    title=f"Part {index + 1}",
                    start_seconds=cumulative / DSD_RATE,
                    duration_seconds=count / DSD_RATE,
                )
            )
            cumulative += count
        return Disc(
            source=str(whole),
            kind="dsf",
            title="Live",
            artist="Kedr",
            areas=[Area(index=0, mode="stereo", label="Стерео", channels=2, tracks=tracks)],
            track_files={index + 1: str(path) for index, path in enumerate(paths)},
        )

    def test_gapless_keeps_samples_continuous(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        whole, pieces = self._slices(3)
        base = {"rate": 88200, "bits": 16, "lowpass": 30000, "compression": 5}
        _folder, files = convert_loaded(
            self._disc(whole, pieces),
            str(self.root / "gapless"),
            EncodeSettings(gapless=True, **base),
        )
        self.assertEqual(len(files), 3)
        _folder2, reference = convert_loaded(
            self._disc(whole, [whole]),
            str(self.root / "reference"),
            EncodeSettings(**base),
        )
        joined = _pcm_concat(files)
        single = _pcm(reference[0])
        self.assertEqual(len(joined), len(single))
        # Стыки не должны менять сэмплы: допускаем только шум дизера (LSB).
        worst = max((abs(a - b) for a, b in zip(joined, single)), default=0.0)
        self.assertLess(worst, 1e-3)

    def test_gapless_single_track_length_matches_plain(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        whole, _pieces = self._slices(1)
        base = {"rate": 88200, "bits": 16, "lowpass": 30000, "compression": 5}
        _f1, smooth = convert_loaded(
            self._disc(whole, [whole]),
            str(self.root / "smooth"),
            EncodeSettings(gapless=True, **base),
        )
        _f2, plain = convert_loaded(
            self._disc(whole, [whole]),
            str(self.root / "plain"),
            EncodeSettings(**base),
        )
        self.assertEqual(len(_pcm(smooth[0])), len(_pcm(plain[0])))


class SplitCommandTests(unittest.TestCase):
    def test_split_does_not_resample_and_keeps_mask(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        settings = EncodeSettings(channels=6, layout="5.1(side)", gapless=True)
        master = " ".join(build_master_cmd(Path("in.dsf"), Path("m.flac"), settings, False))
        split = " ".join(
            build_split_cmd(Path("m.flac"), Path("t.flac"), settings, {"title": "x"}, 0, 1000)
        )
        self.assertIn("channelmap=", master)
        self.assertIn("aresample=", master)
        self.assertIn("WAVEFORMATEXTENSIBLE_CHANNEL_MASK=0x60f", master)
        self.assertIn("atrim=start_sample=0:end_sample=1000", split)
        self.assertNotIn("aresample", split)
        self.assertNotIn("channelmap", split)
        self.assertIn("WAVEFORMATEXTENSIBLE_CHANNEL_MASK=0x60f", split)


def _pcm(path: Path):
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-f", "f32le", "-"]
    )
    data = array.array("f")
    data.frombytes(raw[: len(raw) // 4 * 4])
    return data


def _pcm_concat(paths: list[Path]):
    merged = array.array("f")
    for path in paths:
        merged.extend(_pcm(path))
    return merged


if __name__ == "__main__":
    unittest.main()

