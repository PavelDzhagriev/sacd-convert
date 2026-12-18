import json
import re
import shutil
import subprocess
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from kedr.jobs import Job, _run_shelf
from kedr.measure import album_lufs, gain_text, parse_report, peak_text, publish
from kedr.models import EncodeSettings
from kedr.shelf import discover, estimate_shelf
from kedr.tools import ProcSlot, ffmpeg_path
from tests.dsfutil import write_tone_dsf

_LOUDNESS = """
[Parsed_ebur128] t: 0.1 TARGET:-23 LUFS M:-20.0 S:-20.0 I: -20.0 LUFS LRA: 0.0 LU
[Parsed_ebur128] Summary:

  Integrated loudness:
    I:         -23.4 LUFS
    Threshold: -33.4 LUFS

  Loudness range:
    LRA:         1.0 LU

  Sample peak:
    Peak:       -1.2 dBFS

[Parsed_astats] Overall
[Parsed_astats] Peak level dB: -1.20
[Parsed_astats] Max level: 0.870
"""


class FormulaTests(unittest.TestCase):
    def test_summary_ignores_the_running_meter(self) -> None:
        lufs, peak_db, peak, clipping = parse_report(_LOUDNESS)
        self.assertEqual(lufs, -23.4)
        self.assertEqual(peak_db, -1.2)
        self.assertFalse(clipping)
        self.assertAlmostEqual(peak, 10 ** (-1.2 / 20), places=6)
        self.assertEqual(gain_text(lufs), "+5.40 dB")

    def test_album_loudness_weights_by_duration(self) -> None:
        from kedr.measure import Reading

        quiet = Reading("a", -20.0, -3.0, 0.7, False, 10.0)
        loud = Reading("b", -10.0, -1.0, 0.9, False, 10.0)
        mixed = album_lufs([quiet, loud])
        self.assertLess(mixed, -10.0)
        self.assertGreater(mixed, -20.0)
        self.assertAlmostEqual(mixed, album_lufs([loud, quiet]), places=6)


class DiscoverTests(unittest.TestCase):
    def test_folder_of_dsf_is_one_album_and_iso_is_its_own(self) -> None:
        root = Path(tempfile_dir()) / "shelf"
        (root / "one").mkdir(parents=True)
        (root / "two").mkdir()
        (root / "one" / "a.dsf").write_bytes(b"dsf")
        (root / "one" / "b.dsf").write_bytes(b"dsf")
        (root / "two" / "disc.iso").write_bytes(b"iso")
        albums = discover(str(root))
        self.assertEqual([item.kind for item in albums], ["dsf", "iso"])
        self.assertEqual(len(albums[0].files), 2)
        self.assertEqual(albums[1].files[0].name, "disc.iso")


class BatchAndGainTests(unittest.TestCase):
    def test_batch_writes_a_queue_a_spectrum_and_replaygain(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        root = Path(tempfile_dir()) / "batch"
        first = root / "north"
        second = root / "south"
        first.mkdir(parents=True)
        second.mkdir()
        write_tone_dsf(first / "a.dsf", seconds=0.25, frequency=440)
        write_tone_dsf(second / "b.dsf", seconds=0.25, frequency=880)
        output = root / "out"
        output.mkdir()
        settings = EncodeSettings(rate=44100, bits=16, lowpass=20000, compression=5)
        albums = discover(str(root))
        albums = [item for item in albums if item.kind == "dsf"]
        report = estimate_shelf(str(root / "north"), settings, str(output))
        self.assertEqual(report["albums"][0]["tracks"], 1)
        job = Job()
        job.kind = "batch"
        job.seed_albums(albums)
        job.request_skip_album(1)
        _run_shelf(job, albums, str(output), settings, "", None, False, "hifi-cd")
        self.assertEqual(job.status, "done")
        self.assertEqual(job.albums[1]["status"], "skipped")
        queues = list(output.rglob(".kedr-queue.json"))
        self.assertGreaterEqual(len(queues), 2)
        flacs = list(output.rglob("*.flac"))
        self.assertEqual(len(flacs), 1)
        flac = flacs[0]
        self.assertFalse(list(flac.parent.glob("*.spectrum.png")))
        spectrum = job.spectrum_file(0, 1)
        self.assertEqual(spectrum, flac.resolve())
        levels = (flac.parent / "levels.txt").read_text(encoding="utf-8")
        self.assertNotIn(".spectrum.png", levels)
        self.assertIn("REPLAYGAIN", levels)
        self.assertIn("Сэмплы не менялись", levels)
        tags = _tags(flac)
        cached = json.loads((flac.parent / ".kedr-measure.json").read_text(encoding="utf-8"))
        stored = cached["tracks"][flac.name]["lufs"]
        self.assertEqual(tags["REPLAYGAIN_TRACK_GAIN"], gain_text(stored))
        self.assertEqual(tags["REPLAYGAIN_ALBUM_GAIN"], gain_text(stored))
        self.assertEqual(tags["REPLAYGAIN_TRACK_PEAK"], peak_text(cached["tracks"][flac.name]["peak"]))
        self.assertEqual(tags["REPLAYGAIN_REFERENCE_LOUDNESS"], "89.0 dB")
        again = _integrated(flac)
        self.assertAlmostEqual(again, stored, delta=0.05)
        calls = {"n": 0}
        real = __import__("kedr.measure", fromlist=["run_piped"]).run_piped

        def counting(*args, **kwargs):
            command = args[0]
            if any("ebur128" in part for part in command):
                calls["n"] += 1
            return real(*args, **kwargs)

        with patch("kedr.measure.run_piped", counting):
            publish(flac.parent, [flac], settings, threading.Event(), ProcSlot())
        self.assertEqual(calls["n"], 0)

    def test_lossy_keeps_the_reading_and_skips_the_tag(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        folder = Path(tempfile_dir()) / "opus"
        folder.mkdir()
        source = folder / "tone.dsf"
        write_tone_dsf(source, seconds=0.3, frequency=440)
        from kedr.pipeline import convert
        from kedr.tools import ffmpeg_has_opus

        if not ffmpeg_has_opus():
            self.skipTest("ffmpeg has no libopus")
        output = folder / "out"
        settings = EncodeSettings(format="opus", rate=48000, bits=16, lowpass=20000, bitrate=128)
        album, files = convert(str(source), str(output), settings)
        self.assertTrue((album / "levels.txt").is_file())
        text = (album / "levels.txt").read_text(encoding="utf-8")
        self.assertIn("не записаны", text)
        tags = _tags(files[0])
        self.assertNotIn("REPLAYGAIN_TRACK_GAIN", tags)

    def test_player_applies_the_written_gain(self) -> None:
        player = _player()
        if player is None or shutil.which("ffmpeg") is None:
            self.skipTest("no ffmpeg or supported player")
        folder = Path(tempfile_dir()) / "player"
        folder.mkdir()
        flac = folder / "quiet.flac"
        _quiet_flac(flac)
        publish(folder, [flac], EncodeSettings(), threading.Event(), ProcSlot())
        tags = _tags(flac)
        gain = float(tags["REPLAYGAIN_TRACK_GAIN"].split()[0])
        plain = folder / "plain.wav"
        gained = folder / "gained.wav"
        _render(player, flac, plain, enabled=False)
        _render(player, flac, gained, enabled=True)
        delta = _rms_db(gained) - _rms_db(plain)
        self.assertAlmostEqual(delta, gain, delta=1.5)


def _tags(path: Path) -> dict[str, str]:
    completed = subprocess.run(
        [_ffprobe(), "-v", "error", "-show_entries", "format_tags", "-of", "json", str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    payload = json.loads(completed.stdout or "{}")
    raw = payload.get("format", {}).get("tags") or {}
    return {str(key).upper(): str(value) for key, value in raw.items()}


def _ffprobe() -> str:
    from kedr.tools import ffprobe_path

    return str(ffprobe_path())


def _integrated(path: Path) -> float:
    completed = subprocess.run(
        [str(ffmpeg_path()), "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        check=False,
        capture_output=True,
        text=True,
    )
    summary = completed.stderr.split("Integrated loudness:", 1)
    match = re.search(r"I:\s+(-?\d+(?:\.\d+)?)\s+LUFS", summary[-1] if len(summary) == 2 else "")
    if match is None:
        raise AssertionError(completed.stderr[-500:])
    return float(match.group(1))


def _quiet_flac(path: Path) -> None:
    subprocess.run(
        [
            str(ffmpeg_path()),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-af",
            "volume=0.05",
            "-c:a",
            "flac",
            str(path),
        ],
        check=True,
    )


def _player() -> str | None:
    # VLC 3.0 не кладёт vorbis-комментарии FLAC в audio_replay_gain, поэтому
    # доказательством служит mpv: он читает те же REPLAYGAIN_* и применяет их.
    for candidate in (shutil.which("mpv") or "", "/opt/homebrew/bin/mpv"):
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def _render(player: str, source: Path, target: Path, *, enabled: bool) -> None:
    cmd = [
        player,
        "--really-quiet",
        "--no-video",
        f"--replaygain={'track' if enabled else 'no'}",
        "--replaygain-preamp=0",
        "--replaygain-clip=no",
        "--ao=pcm",
        f"--ao-pcm-file={target}",
        "--ao-pcm-waveheader=yes",
        str(source),
    ]
    completed = subprocess.run(cmd, check=False, capture_output=True, timeout=30)
    if not target.is_file() or target.stat().st_size < 1000:
        detail = (completed.stderr or b"").decode("utf-8", "replace")[-400:]
        raise AssertionError(f"{Path(player).name} не записал {target.name}: {detail}")


class SpectrumReadyTests(unittest.TestCase):
    def test_spectrum_is_marked_when_the_track_is_done(self) -> None:
        job = Job()
        job.track(1, "encoding", 40)
        self.assertEqual(job.snapshot()["spectra"], {})
        job.track(1, "done", 100, "/tmp/kedr-not-a-file.flac")
        self.assertEqual(job.snapshot()["spectra"], {"0": [1]})
        self.assertIsNone(job.spectrum_file(0, 1))
        job.begin_album(2)
        job.track(3, "done", 100, "/tmp/kedr-other.mp3")
        spectra = job.snapshot()["spectra"]
        self.assertEqual(spectra["0"], [1])
        self.assertEqual(spectra["2"], [3])
        job.track(4, "error", 100, "/tmp/kedr-bad.flac", error="нет")
        self.assertEqual(job.snapshot()["spectra"]["2"], [3])


def _rms_db(path: Path) -> float:
    completed = subprocess.run(
        [str(ffmpeg_path()), "-hide_banner", "-i", str(path), "-af", "astats=metadata=1:reset=0", "-f", "null", "-"],
        check=False,
        capture_output=True,
        text=True,
    )
    overall = completed.stderr.rsplit("Overall", 1)[-1]
    match = re.search(r"RMS level dB:\s+(-?\d+(?:\.\d+)?)", overall)
    if match is None:
        raise AssertionError(completed.stderr[-400:])
    return float(match.group(1))


_TMP: Path | None = None


def tempfile_dir() -> Path:
    global _TMP
    if _TMP is None:
        import tempfile

        _TMP = Path(tempfile.mkdtemp(prefix="kedr-shelf-"))
    return _TMP


if __name__ == "__main__":
    unittest.main()
