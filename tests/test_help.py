import subprocess
import sys
import unittest
from pathlib import Path

from kedr.help import help_text
from kedr.models import KedrError


ROOT = Path(__file__).resolve().parents[1]


class HelpTests(unittest.TestCase):
    def test_help_topics_cover_usage(self) -> None:
        index = help_text()
        self.assertIn("kedr help convert", index)
        self.assertIn("watched folder", help_text("server"))
        self.assertIn("(2)", help_text("folders"))
        self.assertIn("PCM", help_text("formats"))
        with self.assertRaises(KedrError):
            help_text("unknown")

    def test_cli_help_and_convert_help(self) -> None:
        root = subprocess.run(
            [sys.executable, "-m", "kedr", "--help"],
            check=False,
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        self.assertEqual(root.returncode, 0, root.stderr)
        self.assertIn("kedr help convert", root.stdout)
        self.assertIn("help", root.stdout)

        topic = subprocess.run(
            [sys.executable, "-m", "kedr", "help", "server"],
            check=False,
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        self.assertEqual(topic.returncode, 0, topic.stderr)
        self.assertIn("--server-folder", topic.stdout)
        self.assertIn("Plex", topic.stdout)

        convert = subprocess.run(
            [sys.executable, "-m", "kedr", "convert", "--help"],
            check=False,
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        self.assertEqual(convert.returncode, 0, convert.stderr)
        self.assertIn("--server-folder", convert.stdout)
        self.assertIn("Для Plex нужен PCM", convert.stdout)
        self.assertIn("python3 -m kedr convert", convert.stdout)

    def test_window_has_help_buttons(self) -> None:
        page = (ROOT / "kedr" / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="help-pop"', page)
        self.assertIn('data-help="helpSource"', page)
        self.assertIn('data-help="helpSave"', page)
        self.assertIn('data-help="helpServer"', page)
