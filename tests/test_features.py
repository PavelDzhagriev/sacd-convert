import json
import os
import shutil
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from kedr.check import dsf_warnings, dry_run
from kedr.jobs import Job
from kedr.lookup import parse_detail, parse_search
from kedr.models import Area, Disc, EncodeSettings, KedrError, Track
from kedr.pipeline import _select_tracks, build_ffmpeg_cmd
from kedr.preview import plan_slices, snap_to_silence
from kedr.profiles import settings_for
from kedr.queuefile import coarse_status, write_log
from kedr.tags import metadata_for
from tests.dsfutil import write_tone_dsf


class ProfileTests(unittest.TestCase):
    def test_hifi_and_phone_profiles_are_valid(self) -> None:
        hifi = settings_for("hifi-96")
        assert hifi is not None
        hifi.validate()
        self.assertEqual((hifi.format, hifi.rate, hifi.bits), ("flac", 96000, 24))
        phone = settings_for("phone-opus")
        assert phone is not None
        phone.validate()
        self.assertEqual(phone.suffix, "opus")
        cd = settings_for("hifi-cd")
        assert cd is not None
        cd.validate()
        self.assertEqual((cd.rate, cd.bits), (44100, 16))

    def test_unknown_profile_is_absent(self) -> None:
        self.assertIsNone(settings_for("tape"))


class QueueTests(unittest.TestCase):
    def test_order_follows_the_request(self) -> None:
        area = Area(
            index=0,
            mode="stereo",
            label="Стерео",
            channels=2,
            tracks=[Track(number=1, title="A"), Track(number=2, title="B"), Track(number=3, title="C")],
        )
        chosen = _select_tracks(area, [3, 1])
        self.assertEqual([track.number for track in chosen], [3, 1])

    def test_log_uses_coarse_status_and_move(self) -> None:
        root = Path(self.id().split(".")[-1])
        folder = Path(tempfile_dir()) / "queue"
        folder.mkdir()
        job = Job()
        job.seed([Track(number=1, title="A"), Track(number=2, title="B")])
        job.bind_log(folder, "archive")
        job.move(2, -1)
        job.track(1, "encoding", 40)
        payload = json.loads((folder / ".kedr-queue.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["profile"], "archive")
        self.assertEqual([item["number"] for item in payload["tracks"]], [2, 1])
        self.assertEqual(payload["tracks"][1]["status"], "running")
        self.assertEqual(coarse_status("extracting"), "running")
        job.track(2, "done", 100)
        with self.assertRaises(KedrError):
            job.move(1, -1)

    def test_queue_rename_retries(self) -> None:
        folder = Path(tempfile_dir()) / "retry"
        folder.mkdir()
        target = folder / ".kedr-queue.json"
        calls = {"n": 0}
        real = os.replace

        def flaky(src, dst) -> None:
            calls["n"] += 1
            if calls["n"] < 3:
                raise PermissionError("busy")
            real(src, dst)

        with patch("kedr.queuefile.os.replace", flaky):
            with patch("kedr.queuefile.time.sleep"):
                write_log(target, {"tracks": []})
        self.assertEqual(calls["n"], 3)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["tracks"], [])

    def test_pause_holds_the_turn(self) -> None:
        job = Job()
        job.set_paused(True)
        done: list[int] = []

        def run() -> None:
            job.wait_turn()
            done.append(1)

        thread = threading.Thread(target=run)
        thread.start()
        time.sleep(0.25)
        self.assertEqual(done, [])
        job.set_paused(False)
        thread.join(1)
        self.assertEqual(done, [1])


class PreviewPlanTests(unittest.TestCase):
    def test_short_file_stays_whole(self) -> None:
        self.assertEqual(plan_slices(12, lambda _target: [0]), [(0.0, 12.0)])
        self.assertEqual(plan_slices(0, lambda _target: []), [])

    def test_cuts_snap_to_nearby_silence(self) -> None:
        def silence_at(target: float) -> list[float]:
            return [target - 0.4]

        slices = plan_slices(100, silence_at)
        self.assertEqual(slices[0], (0.0, 10.0))
        self.assertEqual(slices[1], (44.6, 10.0))
        self.assertEqual(slices[2], (89.6, 10.0))
        self.assertEqual(snap_to_silence(45, [10], 1.2), 45)


class TagTests(unittest.TestCase):
    def test_user_tags_win_and_musicbrainz_fills_gaps(self) -> None:
        disc = Disc(source="a.iso", kind="iso", title="Альбом", artist="Диск", genre="", date="")
        area = Area(index=0, mode="stereo", label="Стерео", channels=2, tracks=[])
        own = Track(number=1, title="Песня", performer="Диск")
        meta = metadata_for(
            disc,
            area,
            own,
            EncodeSettings(),
            {"date": "1978", "genre": "Jazz", "label": "ECM"},
            {"artist": "Человек", "album": "Свой"},
        )
        self.assertEqual(meta["album"], "Свой")
        self.assertEqual(meta["artist"], "Человек")
        self.assertEqual(meta["date"], "1978")
        self.assertEqual(meta["genre"], "Jazz")
        self.assertIn("ECM", meta["comment"])

        guest = Track(number=2, title="Гость", performer="Гость")
        meta = metadata_for(disc, area, guest, EncodeSettings(), None, {"artist": "Человек"})
        self.assertEqual(meta["artist"], "Гость")
        self.assertEqual(meta["albumartist"], "Человек")
        preview = metadata_for(disc, area, own, EncodeSettings(), None, None, preview=True)
        self.assertTrue(preview["comment"].startswith("Kedr preview"))
        self.assertIn("Кедр", preview["comment"])


class CoverCommandTests(unittest.TestCase):
    def test_cover_is_attached(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        cmd = build_ffmpeg_cmd(
            Path("in.dsf"),
            Path("out.flac"),
            EncodeSettings(),
            {"title": "Весна"},
            cover=Path("cover.jpg"),
        )
        text = " ".join(cmd)
        self.assertIn("cover.jpg", text)
        self.assertIn("attached_pic", text)
        self.assertIn("-map 0:a:0", text)
        self.assertIn("-map 1:v:0", text)


class InspectTests(unittest.TestCase):
    def test_truncated_dsf_is_suspicious(self) -> None:
        folder = Path(tempfile_dir())
        source = folder / "tone.dsf"
        write_tone_dsf(source, seconds=0.2, frequency=440)
        self.assertEqual(dsf_warnings(source), [])
        data = source.read_bytes()
        source.write_bytes(data[:-80])
        self.assertIn("Размер DSF не сходится с заголовком.", dsf_warnings(source))

    def test_dry_run_reports_a_clean_dsf(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        folder = Path(tempfile_dir())
        source = folder / "clean.dsf"
        write_tone_dsf(source, seconds=0.2, frequency=440)
        report = dry_run(str(source), str(folder), EncodeSettings(), "stereo", None)
        self.assertEqual(report["tracks"], 1)
        self.assertEqual(report["warnings"], [])
        self.assertIn("Подозрительных файлов: 0", report["summary"])


class LookupParseTests(unittest.TestCase):
    def test_search_and_detail(self) -> None:
        found = parse_search({"releases": [{"id": "abc", "date": "1978-03-01", "title": "Альбом"}]})
        self.assertEqual(found["mbid"], "abc")
        self.assertEqual(found["date"], "1978")
        detail = parse_detail(
            {
                "id": "abc",
                "date": "1978",
                "genres": [{"name": "Jazz"}],
                "label-info": [{"label": {"name": "ECM"}}],
            }
        )
        self.assertEqual(detail["genre"], "Jazz")
        self.assertEqual(detail["label"], "ECM")
        self.assertEqual(parse_search({}), {})


_TMP: Path | None = None


def tempfile_dir() -> Path:
    global _TMP
    if _TMP is None:
        import tempfile

        _TMP = Path(tempfile.mkdtemp(prefix="kedr-features-"))
    return _TMP


def tearDownModule() -> None:
    if _TMP is not None:
        shutil.rmtree(_TMP, ignore_errors=True)
