import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from kedr.check import dry_run
from kedr.jobs import JobStore, launch
from kedr.library import PlexTarget
from kedr.models import EncodeSettings
from kedr.pipeline import Reporter, convert
from kedr.server import KedrServer
from tests.dsfutil import write_tone_dsf


class _Notes(Reporter):
    def __init__(self) -> None:
        self.notes: list[str] = []

    def phase(self, phase: str, message: str) -> None:
        if phase == "library":
            self.notes.append(message)


def _jpeg(path: Path) -> None:
    subprocess.check_call(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=16x16",
            "-frames:v",
            "1",
            str(path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


class ServerFolderTests(unittest.TestCase):
    def setUp(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "tone.dsf"
        write_tone_dsf(self.source, seconds=0.25, frequency=440)
        _jpeg(self.root / "cover.jpg")
        self.output = self.root / "out"
        self.server = self.root / "server"

    def test_dry_run_prints_plan_and_writes_nothing(self) -> None:
        report = dry_run(
            str(self.source),
            str(self.output),
            EncodeSettings(),
            "stereo",
            None,
            str(self.server),
        )
        self.assertEqual(report["album_dir"], str((self.output / "Неизвестный исполнитель — tone").resolve()))
        self.assertEqual(
            report["server_dir"],
            str((self.server / "Неизвестный исполнитель" / "tone").resolve()),
        )
        self.assertIn("01 tone.flac", report["files"])
        self.assertIn("01 - tone.flac", report["server_files"])
        self.assertIn("cover.jpg", report["server_files"])
        self.assertIn("levels.txt", report["server_files"])
        self.assertFalse(self.output.exists())
        self.assertFalse(self.server.exists())

    def test_convert_writes_cover_and_copies_album(self) -> None:
        folder, files = convert(
            str(self.source),
            str(self.output),
            EncodeSettings(rate=176400, bits=24, lowpass=40000, compression=5),
            server_folder=str(self.server),
        )
        self.assertEqual(len(files), 1)
        self.assertTrue((folder / "cover.jpg").is_file())
        self.assertTrue((folder / "levels.txt").is_file())
        placed = self.server / "Неизвестный исполнитель" / "tone"
        self.assertTrue((placed / "01 - tone.flac").is_file())
        self.assertTrue((placed / "cover.jpg").is_file())
        self.assertTrue((placed / "levels.txt").is_file())
        self.assertFalse((placed / files[0].name).exists())

    def test_plex_and_server_folder_copy_the_album_once(self) -> None:
        folder, _files = convert(
            str(self.source),
            str(self.output),
            EncodeSettings(rate=44100, bits=16, lowpass=20000, compression=5),
            server_folder=str(self.server),
            plex=PlexTarget(enabled=True, url="http://127.0.0.1:1", token="secret", section="4"),
        )
        artist = self.server / "Неизвестный исполнитель"
        placed = artist / "tone"
        self.assertTrue(folder.is_dir())
        self.assertEqual(sorted(path.name for path in artist.iterdir()), ["tone"])
        self.assertTrue((placed / "01 - tone.flac").is_file())
        self.assertFalse((artist / "tone (2)").exists())

    def test_unavailable_server_folder_keeps_the_local_album(self) -> None:
        blocked = self.root / "not-a-folder"
        blocked.write_text("no", encoding="utf-8")
        report = _Notes()
        folder, files = convert(
            str(self.source),
            str(self.output),
            EncodeSettings(rate=44100, bits=16, lowpass=20000, compression=5),
            reporter=report,
            server_folder=str(blocked / "library"),
        )
        self.assertTrue(folder.is_dir())
        self.assertTrue(files[0].is_file())
        self.assertTrue(any(note.startswith("library: ") for note in report.notes))
        self.assertFalse((self.server / "Неизвестный исполнитель" / "tone").exists())

        store = JobStore()
        job = launch(
            store,
            str(self.source),
            str(self.root / "job-out"),
            EncodeSettings(rate=44100, bits=16, lowpass=20000, compression=5),
            "stereo",
            None,
            server_folder=str(blocked / "library"),
        )
        seen = job.snapshot()
        for _ in range(80):
            if seen["status"] != "running":
                break
            time.sleep(0.1)
            seen = job.snapshot()
        self.assertEqual(seen["status"], "done", seen)
        self.assertTrue(Path(seen["output_dir"]).is_dir())
        self.assertTrue(seen["library_note"].startswith("library: "))
        self.assertNotEqual(seen["library_note"], "library: ")

    def test_window_payload_with_shared_library_copies_the_album_once(self) -> None:
        kedr = KedrServer(("127.0.0.1", 0), JobStore())
        thread = threading.Thread(target=kedr.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(kedr.shutdown)
        self.addCleanup(kedr.server_close)
        base = f"http://127.0.0.1:{kedr.server_address[1]}"
        payload = {
            "path": str(self.source),
            "output_dir": str(self.output),
            "server_folder": str(self.server),
            "mode": "stereo",
            "tracks": [],
            "rate": 44100,
            "bits": 16,
            "lowpass": 20000,
            "compression": 5,
            "server": "plex",
            "plex": {
                "enabled": True,
                "host": "127.0.0.1",
                "port": 1,
                "token": "secret",
                "section": "4",
                "library": str(self.server),
                "dry_run": False,
            },
        }
        request = urllib.request.Request(
            base + "/api/convert",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            job = json.loads(response.read().decode())
        seen = job
        for _ in range(80):
            if seen["status"] != "running":
                break
            time.sleep(0.1)
            with urllib.request.urlopen(f"{base}/api/jobs/{job['id']}", timeout=5) as response:
                seen = json.loads(response.read().decode())
        self.assertEqual(seen["status"], "done", seen)
        artist = self.server / "Неизвестный исполнитель"
        albums = sorted(path.name for path in artist.iterdir() if path.is_dir() and not path.name.startswith("."))
        self.assertEqual(albums, ["tone"])
        self.assertTrue((artist / "tone" / "01 - tone.flac").is_file())
        self.assertTrue(Path(seen["output_dir"]).is_dir())

    def test_interrupted_server_copy_removes_temp_and_keeps_the_job(self) -> None:
        real_copy = shutil.copy2
        copies = {"count": 0}

        def fail_midway(source, dest, *args, **kwargs):
            copies["count"] += 1
            if copies["count"] >= 2:
                raise OSError("NAS disconnected")
            return real_copy(source, dest, *args, **kwargs)

        store = JobStore()
        with patch("kedr.library.shutil.copy2", side_effect=fail_midway):
            job = launch(
                store,
                str(self.source),
                str(self.output),
                EncodeSettings(rate=44100, bits=16, lowpass=20000, compression=5),
                "stereo",
                None,
                server_folder=str(self.server),
            )
            seen = job.snapshot()
            for _ in range(80):
                if seen["status"] != "running":
                    break
                time.sleep(0.1)
                seen = job.snapshot()
        self.assertEqual(seen["status"], "done", seen)
        local = Path(seen["output_dir"])
        self.assertTrue(local.is_dir())
        self.assertTrue((local / "01 tone.flac").is_file())
        self.assertGreaterEqual(copies["count"], 2)
        leftovers = []
        if self.server.exists():
            leftovers = [path for path in self.server.rglob("*") if path.name.startswith(".kedr-tmp-")]
        self.assertEqual(leftovers, [])
        self.assertFalse((self.server / "Неизвестный исполнитель" / "tone").exists())
        self.assertTrue(seen["library_note"].startswith("library: "))

    def test_window_does_not_send_server_folder_as_plex_library(self) -> None:
        app = Path(__file__).resolve().parents[1] / "kedr" / "web" / "app.js"
        text = app.read_text(encoding="utf-8")
        self.assertIn('library: ""', text)
        self.assertNotIn('library: $("server-folder")', text)

    def test_cli_dry_run_lists_server_path(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "kedr",
                "convert",
                str(self.source),
                "-o",
                str(self.output),
                "--server-folder",
                str(self.server),
                "--dry-run",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn(str((self.server / "Неизвестный исполнитель" / "tone").resolve()), completed.stdout)
        self.assertIn("cover.jpg", completed.stdout)
        self.assertIn("levels.txt", completed.stdout)
        self.assertIn("01 - tone.flac", completed.stdout)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.server.exists())

    def test_batch_copies_each_album_and_notifies_plex(self) -> None:
        shelf = self.root / "shelf"
        north = shelf / "north"
        south = shelf / "south"
        north.mkdir(parents=True)
        south.mkdir()
        write_tone_dsf(north / "a.dsf", seconds=0.25, frequency=440)
        write_tone_dsf(south / "b.dsf", seconds=0.25, frequency=880)
        kedr = KedrServer(("127.0.0.1", 0), JobStore())
        thread = threading.Thread(target=kedr.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(kedr.shutdown)
        self.addCleanup(kedr.server_close)
        base = f"http://127.0.0.1:{kedr.server_address[1]}"
        payload = {
            "path": str(shelf),
            "output_dir": str(self.output),
            "server_folder": str(self.server),
            "rate": 44100,
            "bits": 16,
            "lowpass": 20000,
            "compression": 5,
            "server": "plex",
            "plex": {
                "enabled": True,
                "host": "127.0.0.1",
                "port": 1,
                "token": "secret",
                "section": "4",
                "library": "",
                "dry_run": False,
            },
        }
        request = urllib.request.Request(
            base + "/api/batch",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            job = json.loads(response.read().decode())
        seen = job
        for _ in range(120):
            if seen["status"] != "running":
                break
            time.sleep(0.15)
            with urllib.request.urlopen(f"{base}/api/jobs/{job['id']}", timeout=5) as response:
                seen = json.loads(response.read().decode())
        self.assertEqual(seen["status"], "done", seen)
        self.assertEqual([album["status"] for album in seen["albums"]], ["done", "done"])
        artist = self.server / "Неизвестный исполнитель"
        self.assertEqual(sorted(path.name for path in artist.iterdir() if path.is_dir()), ["a", "b"])
        self.assertTrue((artist / "a" / "01 - a.flac").is_file())
        self.assertTrue((artist / "b" / "01 - b.flac").is_file())
        self.assertTrue((self.output / "Неизвестный исполнитель — a").is_dir())
        self.assertTrue((self.output / "Неизвестный исполнитель — b").is_dir())
        self.assertEqual(seen["library_note"], "ConnectionRefusedError")

    def test_cli_plex_library_and_server_folder_make_two_copies(self) -> None:
        plex_library = self.root / "plex-library"
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "kedr",
                "convert",
                str(self.source),
                "-o",
                str(self.output),
                "--server-folder",
                str(self.server),
                "--plex",
                "--plex-library",
                str(plex_library),
                "--plex-url",
                "http://127.0.0.1:1",
                "--plex-token",
                "secret",
                "--plex-section",
                "4",
                "--rate",
                "44100",
                "--bits",
                "16",
                "--lowpass",
                "20000",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        local = self.output / "Неизвестный исполнитель — tone"
        server_copy = self.server / "Неизвестный исполнитель" / "tone"
        plex_copy = plex_library / "Неизвестный исполнитель" / "tone"
        self.assertTrue((local / "01 tone.flac").is_file())
        self.assertTrue((server_copy / "01 - tone.flac").is_file())
        self.assertTrue((plex_copy / "01 - tone.flac").is_file())
        self.assertNotEqual(server_copy.resolve(), plex_copy.resolve())
        self.assertFalse((self.server / "Неизвестный исполнитель" / "tone (2)").exists())
        self.assertFalse((plex_library / "Неизвестный исполнитель" / "tone (2)").exists())
