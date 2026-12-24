import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kedr.models import EncodeSettings, KedrError
from kedr.pipeline import Reporter, convert
from tests.dsfutil import write_tone_dsf


class _Watch(Reporter):
    def __init__(self, root: Path, album: str) -> None:
        self.root = root
        self.album = album
        self.saw_staging = False
        self.saw_final_early = False

    def track(self, number, status, percent=None, path=None, error=None) -> None:
        if status != "encoding" or not self.root.is_dir():
            return
        names = {child.name for child in self.root.iterdir()}
        if self.album in names:
            self.saw_final_early = True
        if any(name.startswith(".kedr-tmp-") for name in names):
            self.saw_staging = True


class AtomicAlbumTests(unittest.TestCase):
    def setUp(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "tone.dsf"
        write_tone_dsf(self.source, seconds=0.25, frequency=440)
        self.output = self.root / "out"
        self.settings = EncodeSettings(rate=44100, bits=16, lowpass=20000, compression=5)
        self.album = "Неизвестный исполнитель — tone"

    def test_album_appears_only_when_complete(self) -> None:
        watch = _Watch(self.output, self.album)
        folder, files = convert(str(self.source), str(self.output), self.settings, reporter=watch)
        self.assertTrue(watch.saw_staging)
        self.assertFalse(watch.saw_final_early)
        self.assertEqual(folder, (self.output / self.album).resolve())
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].is_file())
        self.assertTrue((folder / "levels.txt").is_file())
        self.assertFalse(any(child.name.startswith(".kedr-tmp-") for child in self.output.iterdir()))

    def test_existing_album_gets_a_suffix(self) -> None:
        first, first_files = convert(str(self.source), str(self.output), self.settings)
        marker = first / "keep.txt"
        marker.write_text("keep", encoding="utf-8")
        second, second_files = convert(str(self.source), str(self.output), self.settings)
        self.assertEqual(first.name, self.album)
        self.assertEqual(second.name, f"{self.album} (2)")
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")
        self.assertTrue(first_files[0].is_file())
        self.assertTrue(second_files[0].is_file())
        self.assertNotEqual(first_files[0], second_files[0])

    def test_failed_write_removes_the_temporary_folder(self) -> None:
        with patch("kedr.pipeline._write_cover_sidecar", side_effect=KedrError("boom")):
            with self.assertRaises(KedrError):
                convert(str(self.source), str(self.output), self.settings)
        self.assertTrue(self.output.is_dir())
        self.assertEqual(list(self.output.iterdir()), [])
