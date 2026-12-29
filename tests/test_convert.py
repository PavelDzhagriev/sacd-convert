import json
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from kedr.check import verify_output
from kedr.models import Area, Disc, EncodeSettings, KedrError, Track
from kedr.pipeline import _fit_lowpass, _interesting_error, _relax_dsf_layout, build_ffmpeg_cmd, convert
from kedr.probe import probe
from kedr.server import KedrServer, _byte_span
from kedr.jobs import JobStore
from kedr.tools import find_tool, ffprobe_path
from tests.dsfutil import write_tone_dsf


class ConvertTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_dsf_becomes_24bit_flac_with_tone(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        source = self.root / "tone.dsf"
        write_tone_dsf(source, seconds=0.25, frequency=440)
        folder, files = convert(
            str(source),
            str(self.root / "albums"),
            EncodeSettings(rate=176400, bits=24, lowpass=40000, compression=5),
        )
        self.assertTrue(folder.is_dir())
        self.assertEqual(len(files), 1)
        info = _probe(files[0])
        stream = info["streams"][0]
        self.assertEqual(stream["codec_name"], "flac")
        self.assertEqual(int(stream["sample_rate"]), 176400)
        self.assertEqual(int(stream["bits_per_raw_sample"]), 24)
        self.assertEqual(info["format"]["tags"]["title"], "tone")
        self.assertGreater(_magnitude(files[0], 440), 0.05)
        self.assertLess(_magnitude(files[0], 1000), 0.01)

    def test_command_uses_soxr_when_available(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        with patch("kedr.pipeline.ffmpeg_has_soxr", return_value=True):
            cmd = build_ffmpeg_cmd(
                Path("in.dsf"),
                Path("out.flac"),
                EncodeSettings(),
                {"title": "Весна"},
            )
        text = " ".join(cmd)
        self.assertIn("aresample=", text)
        self.assertIn("precision=20", text)
        self.assertIn("precision=f64", text)
        self.assertIn("bits_per_raw_sample:a", text)
        self.assertIn("-map 0:a:0", text)
        self.assertIn("title=Весна", text)

    def test_bad_iso_is_explained(self) -> None:
        if find_tool("KEDR_SACD_EXTRACT", "sacd_extract") is None:
            self.skipTest("sacd_extract is not built")
        fake = self.root / "not-sacd.iso"
        fake.write_text("this is not a scarletbook image", encoding="utf-8")
        with self.assertRaises(KedrError) as caught:
            probe(str(fake))
        self.assertIn("SACD", str(caught.exception))

    def test_http_converts_dsf(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        source = self.root / "http-tone.dsf"
        write_tone_dsf(source, seconds=0.2, frequency=440)
        output = self.root / "http-out"
        server = KedrServer(("127.0.0.1", 0), JobStore())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"

        page = urllib.request.urlopen(base + "/", timeout=5)
        self.assertIn("Кедр", page.read().decode())
        health = _json(base + "/api/health")
        self.assertTrue(health["ffmpeg"]["ok"])

        disc = _json(base + "/api/probe", {"path": str(source)})
        self.assertEqual(disc["kind"], "dsf")
        self.assertEqual(disc["areas"][0]["tracks"][0]["title"], "http-tone")

        job = _json(
            base + "/api/convert",
            {
                "path": str(source),
                "output_dir": str(output),
                "mode": "stereo",
                "tracks": [],
                "rate": 88200,
                "bits": 16,
                "lowpass": 30000,
                "compression": 5,
            },
        )
        seen = job
        for _ in range(80):
            if seen["status"] != "running":
                break
            import time

            time.sleep(0.25)
            seen = _json(f"{base}/api/jobs/{job['id']}")
        self.assertEqual(seen["status"], "done", seen)
        flac = Path(seen["files"][0])
        self.assertTrue(flac.is_file())
        info = _probe(flac)
        self.assertEqual(int(info["streams"][0]["sample_rate"]), 88200)

    def test_http_multichannel_surround_reaches_output(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        source = self.root / "http-multi.dsf"
        write_tone_dsf(
            source, seconds=0.12, channels=6,
            frequencies=[300, 400, 500, 600, 700, 800],
        )
        output = self.root / "http-multi-out"
        server = KedrServer(("127.0.0.1", 0), JobStore())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        job = _json(
            base + "/api/convert",
            {
                "path": str(source),
                "output_dir": str(output),
                "mode": "multi",
                "tracks": [],
                "rate": 88200,
                "bits": 24,
                "lowpass": 40000,
                "compression": 5,
                "surround": "back",
            },
        )
        seen = job
        for _ in range(80):
            if seen["status"] != "running":
                break
            import time

            time.sleep(0.25)
            seen = _json(f"{base}/api/jobs/{job['id']}")
        self.assertEqual(seen["status"], "done", seen)
        flac = Path(seen["files"][0])
        stream = _probe(flac)["streams"][0]
        self.assertEqual(int(stream["channels"]), 6)
        self.assertEqual(stream["channel_layout"], "5.1")
        self.assertEqual(_channel_mask(flac), "0x3f")

    def test_mp3_rejects_hires_rate(self) -> None:
        settings = EncodeSettings(format="mp3", rate=176400, lowpass=20000, bitrate=320)
        with self.assertRaises(KedrError) as caught:
            settings.validate()
        self.assertIn("44,1", str(caught.exception))

    def test_mp3_command_uses_lame(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        cmd = build_ffmpeg_cmd(
            Path("in.dsf"),
            Path("out.mp3"),
            EncodeSettings(format="mp3", rate=44100, lowpass=20000, bitrate=320),
            {"title": "Весна"},
        )
        text = " ".join(cmd)
        self.assertIn("libmp3lame", text)
        self.assertIn("-b:a 320k", text)
        self.assertIn("osr=44100", text)
        self.assertNotIn("bits_per_raw_sample", text)

    def test_dsf_becomes_mp3(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        source = self.root / "tone.dsf"
        write_tone_dsf(source, seconds=0.2, frequency=440)
        _folder, files = convert(
            str(source),
            str(self.root / "albums"),
            EncodeSettings(format="mp3", rate=44100, lowpass=20000, bitrate=320),
        )
        self.assertEqual(files[0].suffix, ".mp3")
        stream = _probe(files[0])["streams"][0]
        self.assertEqual(stream["codec_name"], "mp3")
        self.assertEqual(int(stream["sample_rate"]), 44100)
        self.assertEqual(int(stream["channels"]), 2)

    def test_mp3_refuses_multichannel(self) -> None:
        disc = Disc(
            source="ignored.dsf",
            kind="dsf",
            title="Зал",
            artist="Кедр",
            areas=[
                Area(
                    index=0,
                    mode="multi",
                    label="5.1",
                    channels=6,
                    tracks=[Track(number=1, title="Зал", duration_seconds=1)],
                )
            ],
        )
        with patch("kedr.pipeline.probe", return_value=disc):
            with self.assertRaises(KedrError) as caught:
                convert(
                    "ignored.dsf",
                    str(self.root),
                    EncodeSettings(format="mp3", rate=44100, lowpass=20000, bitrate=320),
                    mode="multi",
                )
        self.assertIn("FLAC", str(caught.exception))

    def test_ffmpeg_trailer_is_not_the_reason(self) -> None:
        text = _interesting_error(
            [
                "[in#0] Channel count mismatch",
                "Error opening input file x.dsf.",
                "Conversion failed!",
            ]
        )
        self.assertIn("mismatch", text)
        text = _interesting_error(
            [
                "[Parsed_lowpass_0] Invalid frequency and/or width!",
                "[af#0:0] Terminating thread with return code -22 (Invalid argument)",
            ]
        )
        self.assertIn("frequency", text)

    def test_lowpass_stays_under_pcm_nyquist(self) -> None:
        import struct

        source = self.root / "rate.dsf"
        write_tone_dsf(source, seconds=0.05, frequency=440)
        data = bytearray(source.read_bytes())
        struct.pack_into("<I", data, 56, 352800)
        source.write_bytes(data)
        self.assertLess(_fit_lowpass(40000, source), 22050)
        self.assertEqual(_fit_lowpass(40000, self.root / "tone-missing.dsf"), 40000)

    def test_dsf_channel_type_cleared_when_it_disagrees(self) -> None:
        import struct

        source = self.root / "layout.dsf"
        write_tone_dsf(source, seconds=0.05, frequency=440)
        data = bytearray(source.read_bytes())
        struct.pack_into("<I", data, 52, 6)
        source.write_bytes(data)
        _relax_dsf_layout(source)
        channel_type, channels = struct.unpack_from("<II", source.read_bytes(), 48)
        self.assertEqual(channel_type, 0)
        self.assertEqual(channels, 6)
        _relax_dsf_layout(source)
        self.assertEqual(struct.unpack_from("<I", source.read_bytes(), 48)[0], 0)

    def test_stereo_command_has_no_channel_metadata(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        cmd = " ".join(
            build_ffmpeg_cmd(Path("in.dsf"), Path("out.flac"), EncodeSettings(), {"title": "x"})
        )
        self.assertNotIn("channelmap", cmd)
        self.assertNotIn("CHANNEL_MASK", cmd)

    def test_multichannel_command_has_channelmap_and_side_mask(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        settings = EncodeSettings(channels=6, layout="5.1(side)")
        cmd = " ".join(build_ffmpeg_cmd(Path("in.dsf"), Path("out.flac"), settings, {"title": "x"}))
        self.assertIn("channelmap=", cmd)
        self.assertIn("channel_layout='5.1(side)'", cmd)
        self.assertIn("WAVEFORMATEXTENSIBLE_CHANNEL_MASK=0x60f", cmd)

    def test_multichannel_back_uses_plain_mask(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        settings = EncodeSettings(channels=6, layout="5.1")
        cmd = " ".join(build_ffmpeg_cmd(Path("in.dsf"), Path("out.flac"), settings, {"title": "x"}))
        self.assertIn("channel_layout='5.1'", cmd)
        self.assertIn("WAVEFORMATEXTENSIBLE_CHANNEL_MASK=0x3f", cmd)

    def test_six_channel_dsf_becomes_51_side_flac(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        source = self.root / "multi.dsf"
        write_tone_dsf(
            source, seconds=0.12, channels=6,
            frequencies=[300, 400, 500, 600, 700, 800],
        )
        _folder, files = convert(
            str(source),
            str(self.root / "multi-albums"),
            EncodeSettings(rate=176400, bits=24, lowpass=40000, compression=5, surround="side"),
        )
        stream = _probe(files[0])["streams"][0]
        self.assertEqual(int(stream["channels"]), 6)
        self.assertEqual(stream["channel_layout"], "5.1(side)")
        self.assertEqual(int(stream["sample_rate"]), 176400)
        self.assertEqual(_channel_mask(files[0]), "0x60f")

    def test_surround_switch_keeps_the_samples(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        source = self.root / "switch.dsf"
        write_tone_dsf(
            source, seconds=0.12, channels=6,
            frequencies=[300, 400, 500, 600, 700, 800],
        )
        base = {"rate": 176400, "bits": 24, "lowpass": 40000, "compression": 5}
        _f1, side = convert(
            str(source), str(self.root / "side"), EncodeSettings(surround="side", **base)
        )
        _f2, back = convert(
            str(source), str(self.root / "back"), EncodeSettings(surround="back", **base)
        )
        # side<->back это перемаркировка: сэмплы и порядок каналов совпадают.
        self.assertEqual(_pcm(side[0]), _pcm(back[0]))
        self.assertEqual(_channel_mask(side[0]), "0x60f")
        self.assertEqual(_channel_mask(back[0]), "0x3f")


def _json(url: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode())


def _probe(path: Path) -> dict:
    completed = subprocess.run(
        [str(ffprobe_path()), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def _channel_mask(path: Path) -> str:
    """WAVEFORMATEXTENSIBLE_CHANNEL_MASK из FLAC напрямую.

    ffprobe этот тег прячет: FLAC-демуксер ffmpeg превращает его в раскладку.
    """
    data = path.read_bytes()
    if data[:4] != b"fLaC":
        return ""
    pos = 4
    while pos + 4 <= len(data):
        header = data[pos]
        last = header & 0x80
        block_type = header & 0x7F
        length = int.from_bytes(data[pos + 1 : pos + 4], "big")
        body = data[pos + 4 : pos + 4 + length]
        if block_type == 4:  # VORBIS_COMMENT
            return _vorbis_mask(body)
        pos += 4 + length
        if last:
            break
    return ""


def _vorbis_mask(body: bytes) -> str:
    pos = 0
    vendor = int.from_bytes(body[pos : pos + 4], "little")
    pos += 4 + vendor
    count = int.from_bytes(body[pos : pos + 4], "little")
    pos += 4
    for _ in range(count):
        length = int.from_bytes(body[pos : pos + 4], "little")
        pos += 4
        text = body[pos : pos + length].decode("utf-8", "replace")
        pos += length
        key, sep, value = text.partition("=")
        if sep and key.upper() == "WAVEFORMATEXTENSIBLE_CHANNEL_MASK":
            return value.strip().lower()
    return ""



def _pcm(path: Path):
    import array

    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-f", "f32le", "-"]
    )
    data = array.array("f")
    data.frombytes(raw[: len(raw) // 4 * 4])
    return data


class CliSettingsTests(unittest.TestCase):
    def test_surround_flag_sets_settings(self) -> None:
        from kedr.cli import _parser, _settings

        args = _parser().parse_args(["convert", "x.iso", "-o", "out", "--surround", "back"])
        settings = _settings(args)
        self.assertEqual(settings.surround, "back")
        self.assertEqual(settings.layout, "")

    def test_layout_flag_overrides_surround(self) -> None:
        from kedr.cli import _parser, _settings

        args = _parser().parse_args(
            ["convert", "x.iso", "-o", "out", "--surround", "side", "--layout", "5.1"]
        )
        settings = _settings(args)
        self.assertEqual(settings.layout, "5.1")

    def test_gapless_flag_sets_settings(self) -> None:
        from kedr.cli import _parser, _settings

        args = _parser().parse_args(["convert", "x.iso", "-o", "out", "--gapless"])
        self.assertTrue(_settings(args).gapless)


class ServerSettingsTests(unittest.TestCase):
    def test_surround_and_layout_reach_settings(self) -> None:
        from kedr.server import _settings

        settings = _settings({"format": "flac", "surround": "back", "layout": "5.1"})
        self.assertEqual(settings.surround, "back")
        self.assertEqual(settings.layout, "5.1")

    def test_gapless_reaches_settings(self) -> None:
        from kedr.server import _settings

        self.assertTrue(_settings({"format": "flac", "gapless": True}).gapless)


class VerifyOutputTests(unittest.TestCase):
    def _file(self) -> Path:
        path = self.root / "verify.flac"
        path.write_bytes(b"\x00" * 64)
        return path

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_multichannel_layout_mismatch_is_reported(self) -> None:
        info = {
            "streams": [
                {"codec_type": "audio", "codec_name": "flac", "channels": 6, "channel_layout": "5.1"}
            ],
            "format": {"duration": "1.0"},
        }
        with patch("kedr.check._probe", return_value=info):
            problem = verify_output(self._file(), EncodeSettings(channels=6, layout="5.1(side)"), 1.0)
        self.assertIn("Раскладка", problem or "")

    def test_matching_layout_passes(self) -> None:
        info = {
            "streams": [
                {"codec_type": "audio", "codec_name": "flac", "channels": 6, "channel_layout": "5.1(side)"}
            ],
            "format": {"duration": "1.0"},
        }
        with patch("kedr.check._probe", return_value=info):
            problem = verify_output(self._file(), EncodeSettings(channels=6, layout="5.1(side)"), 1.0)
        self.assertIsNone(problem)

    def test_stereo_ignores_channel_layout(self) -> None:
        info = {
            "streams": [
                {"codec_type": "audio", "codec_name": "flac", "channels": 2, "channel_layout": "stereo"}
            ],
            "format": {"duration": "1.0"},
        }
        with patch("kedr.check._probe", return_value=info):
            problem = verify_output(self._file(), EncodeSettings(), 1.0)
        self.assertIsNone(problem)


class ResolveChannelsTests(unittest.TestCase):
    def _area(self, channels: int, mode: str = "multi") -> Area:
        return Area(index=0, mode=mode, label="", channels=channels, tracks=[])

    def test_default_multichannel_layout(self) -> None:
        from kedr.pipeline import _resolve_channels

        settings = _resolve_channels(EncodeSettings(surround="side"), self._area(6))
        self.assertEqual(settings.channels, 6)
        self.assertEqual(settings.layout, "5.1(side)")

    def test_back_surround(self) -> None:
        from kedr.pipeline import _resolve_channels

        settings = _resolve_channels(EncodeSettings(surround="back"), self._area(6))
        self.assertEqual(settings.layout, "5.1")

    def test_layout_channels_mismatch_is_rejected(self) -> None:
        from kedr.pipeline import _resolve_channels

        with self.assertRaises(KedrError) as caught:
            _resolve_channels(EncodeSettings(layout="5.0"), self._area(6))
        self.assertIn("каналов", str(caught.exception))

    def test_multichannel_rate_is_snapped(self) -> None:
        from kedr.pipeline import _resolve_channels

        settings = _resolve_channels(EncodeSettings(rate=96000), self._area(6))
        self.assertIn(settings.rate, (88200, 176400, 352800))

    def test_stereo_is_left_alone(self) -> None:
        from kedr.pipeline import _resolve_channels

        settings = _resolve_channels(EncodeSettings(), self._area(2, mode="stereo"))
        self.assertEqual(settings.channels, 2)
        self.assertEqual(settings.layout, "stereo")


class RangeTests(unittest.TestCase):
    def test_byte_span(self) -> None:
        self.assertIsNone(_byte_span(None, 10))
        self.assertEqual(_byte_span("bytes=0-4", 10), (0, 4))
        self.assertEqual(_byte_span("bytes=8-", 10), (8, 9))
        self.assertEqual(_byte_span("bytes=-3", 10), (7, 9))
        with self.assertRaises(ValueError):
            _byte_span("bytes=12-", 10)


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
    rate = 176400 / step
    real = 0.0
    imag = 0.0
    omega = 2 * math.pi * frequency / rate
    for index, sample in enumerate(series):
        real += sample * math.cos(omega * index)
        imag -= sample * math.sin(omega * index)
    return math.hypot(real, imag) / max(1, len(series))


if __name__ == "__main__":
    unittest.main()
