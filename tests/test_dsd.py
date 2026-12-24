import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from kedr.dsd import read_dsd, remux_file
from kedr.models import EncodeSettings, KedrError
from kedr.pipeline import convert
from kedr.tools import ffprobe_path
from tests.dsfutil import write_tone_dsf


class DsdContainerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_dsf_roundtrip_keeps_samples(self) -> None:
        source = self.root / "tone.dsf"
        write_tone_dsf(source, seconds=0.2, frequency=440)
        original = read_dsd(source)
        copy = self.root / "copy.dsf"
        remux_file(source, copy, {"title": "Тон", "artist": "Кедр"})
        again = read_dsd(copy)
        self.assertEqual(again.sample_rate, original.sample_rate)
        self.assertEqual(again.channels, original.channels)
        self.assertEqual(again.sample_count, original.sample_count)
        self.assertEqual(again.planar, original.planar)
        self.assertIn(b"ID3", copy.read_bytes())

    def test_dff_roundtrip_keeps_samples(self) -> None:
        source = self.root / "tone.dsf"
        write_tone_dsf(source, seconds=0.2, frequency=440)
        original = read_dsd(source)
        dff = self.root / "tone.dff"
        remux_file(source, dff, {"title": "Tone", "artist": "Kedr"})
        from_dff = read_dsd(dff)
        self.assertEqual(from_dff.planar, original.planar)
        back = self.root / "back.dsf"
        remux_file(dff, back)
        self.assertEqual(read_dsd(back).planar, original.planar)
        self.assertTrue(dff.read_bytes().startswith(b"FRM8"))

    def test_settings_accept_dsd_formats(self) -> None:
        EncodeSettings(format="dsf").validate()
        EncodeSettings(format="dff").validate()
        with self.assertRaises(KedrError):
            EncodeSettings(format="wav").validate()


class DsdConvertTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_dsf_stays_dsd_and_keeps_the_tone(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        source = self.root / "tone.dsf"
        write_tone_dsf(source, seconds=0.25, frequency=440)
        _folder, files = convert(
            str(source),
            str(self.root / "albums"),
            EncodeSettings(format="dsf"),
        )
        self.assertEqual(files[0].suffix, ".dsf")
        self.assertEqual(read_dsd(files[0]).planar, read_dsd(source).planar)
        info = _probe(files[0])
        self.assertTrue(str(info["streams"][0]["codec_name"]).startswith("dsd_"))
        self.assertEqual(info["format"]["tags"]["title"], "tone")
        self.assertGreater(_magnitude(files[0], 440), 0.05)

    def test_dsf_becomes_dff(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        source = self.root / "tone.dsf"
        write_tone_dsf(source, seconds=0.25, frequency=440)
        _folder, files = convert(
            str(source),
            str(self.root / "albums-dff"),
            EncodeSettings(format="dff"),
        )
        self.assertEqual(files[0].suffix, ".dff")
        self.assertEqual(read_dsd(files[0]).planar, read_dsd(source).planar)
        heard = self.root / "heard.dsf"
        remux_file(files[0], heard)
        self.assertGreater(_magnitude(heard, 440), 0.05)


def _probe(path: Path) -> dict:
    completed = subprocess.run(
        [str(ffprobe_path()), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    import json

    return json.loads(completed.stdout)


def _magnitude(path: Path, frequency: float) -> float:
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-"],
    )
    import array
    import math

    samples = array.array("f")
    samples.frombytes(raw[: len(raw) // 4 * 4])
    step = 4
    series = samples[::step]
    rate = 352800 / step
    real = 0.0
    imag = 0.0
    omega = 2 * math.pi * frequency / rate
    for index, sample in enumerate(series):
        real += sample * math.cos(omega * index)
        imag -= sample * math.sin(omega * index)
    return math.hypot(real, imag) / max(1, len(series))
