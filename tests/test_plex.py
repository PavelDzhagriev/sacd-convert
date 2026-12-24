import json
import shutil
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from kedr.jobs import JobStore
from kedr.library import PlexTarget, list_plex_sections, mask_token, notify_plex, plan_publish, plex_call, publish_album, require_plex_pcm, target_from_payload
from kedr.models import EncodeSettings, KedrError
from kedr.pipeline import Reporter, convert
from kedr.server import KedrServer
from tests.dsfutil import write_tone_dsf


class Capture(Reporter):
    def __init__(self) -> None:
        self.messages: list[str] = []

    def phase(self, phase: str, message: str) -> None:
        self.messages.append(message)


class PlexHandler(BaseHTTPRequestHandler):
    calls: list[tuple[str, str]] = []
    fail = False
    status = 200

    def do_GET(self) -> None:
        token = self.headers.get("X-Plex-Token", "")
        type(self).calls.append((self.path, token))
        if type(self).fail or type(self).status != 200:
            self.send_response(type(self).status if type(self).status != 200 else 503)
            self.end_headers()
            return
        if self.path.startswith("/library/sections") and "/refresh" not in self.path:
            body = {"MediaContainer": {"Directory": [{"key": "4", "type": "artist", "title": "Music"}]}}
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args) -> None:
        return


class PlexPublishTests(unittest.TestCase):
    def setUp(self) -> None:
        PlexHandler.calls = []
        PlexHandler.fail = False
        PlexHandler.status = 200
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), PlexHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def test_plan_copies_when_library_differs(self) -> None:
        with TemporaryDirectory() as raw:
            root = Path(raw)
            album = root / "out" / "Artist — Album"
            album.mkdir(parents=True)
            library = root / "plex"
            plan = plan_publish(album, PlexTarget(library=str(library), enabled=True))
            self.assertTrue(plan.copy)
            self.assertEqual(plan.dest, (library / "Artist" / "Album").resolve())
            self.assertNotIn("token", plan.summary().lower())

    def test_dry_run_does_not_call_or_copy(self) -> None:
        with TemporaryDirectory() as raw:
            root = Path(raw)
            album = root / "Artist — Album"
            album.mkdir()
            (album / "01.flac").write_bytes(b"x")
            library = root / "plex"
            report = Capture()
            publish_album(
                album,
                PlexTarget(url=self.url, token="secret", library=str(library), dry_run=True, enabled=True),
                report,
            )
            self.assertEqual(PlexHandler.calls, [])
            self.assertFalse((library / "Artist" / "Album").exists())
            self.assertTrue(report.messages[0].startswith("Plex: проверка"))
            self.assertNotIn("secret", report.messages[0])

    def test_publish_copies_and_refreshes(self) -> None:
        with TemporaryDirectory() as raw:
            root = Path(raw)
            album = root / "Artist — Album"
            album.mkdir()
            (album / "01.flac").write_bytes(b"x")
            library = root / "plex"
            report = Capture()
            publish_album(
                album,
                PlexTarget(url=self.url, token="secret", section="4", library=str(library), enabled=True),
                report,
            )
            copied = library / "Artist" / "Album" / "01.flac"
            self.assertTrue(copied.is_file())
            paths = [item[0] for item in PlexHandler.calls]
            self.assertEqual(paths, ["/library/sections/4/refresh"])
            self.assertTrue(all(token == "secret" for _path, token in PlexHandler.calls))
            self.assertEqual(report.messages, ["200"])

    def test_server_error_does_not_raise(self) -> None:
        PlexHandler.fail = True
        with TemporaryDirectory() as raw:
            album = Path(raw) / "Artist — Album"
            album.mkdir()
            report = Capture()
            publish_album(album, PlexTarget(url=self.url, token="secret", section="4", enabled=True), report)
            self.assertTrue(album.is_dir())
            self.assertEqual(report.messages, ["503"])

    def test_disabled_target_is_ignored(self) -> None:
        report = Capture()
        publish_album(Path("."), target_from_payload({"enabled": False, "token": "secret"}), report)
        self.assertEqual(report.messages, [])
        self.assertEqual(PlexHandler.calls, [])

    def test_payload_builds_url_from_host_and_port(self) -> None:
        target = target_from_payload({"enabled": True, "host": "192.168.1.8", "port": 32400, "section": "3"})
        self.assertEqual(target.url, "http://192.168.1.8:32400")
        self.assertEqual(target.section, "3")
        self.assertTrue(target.enabled)

    def test_notify_plex_builds_refresh_without_calling(self) -> None:
        call = plex_call("127.0.0.1", 32400, "4", "secret-token-abc123")
        self.assertEqual(call.method, "GET")
        self.assertEqual(call.url, "http://127.0.0.1:32400/library/sections/4/refresh")
        self.assertEqual(call.headers, {"X-Plex-Token": "secret-token-abc123"})
        self.assertEqual(call.timeout, 5)
        self.assertEqual(call.masked_headers()["X-Plex-Token"], "***abc123")
        self.assertEqual(mask_token("secret-token-abc123"), "***abc123")
        self.assertEqual(PlexHandler.calls, [])

    def test_list_plex_sections_returns_title_and_key(self) -> None:
        host = "127.0.0.1"
        port = self.server.server_address[1]
        sections = list_plex_sections(host, port, "secret")
        self.assertEqual(sections, [{"title": "Music", "key": 4}])
        self.assertEqual(PlexHandler.calls, [("/library/sections", "secret")])

    def test_list_plex_sections_reports_http_and_network_errors(self) -> None:
        host = "127.0.0.1"
        port = self.server.server_address[1]
        PlexHandler.status = 401
        with self.assertRaises(KedrError) as unauthorized:
            list_plex_sections(host, port, "wrong")
        self.assertEqual(str(unauthorized.exception), "Plex ответил 401.")
        with self.assertRaises(KedrError) as refused:
            list_plex_sections(host, 1, "secret")
        self.assertEqual(str(refused.exception), "ConnectionRefusedError")
        with self.assertRaises(KedrError) as missing:
            list_plex_sections("", 32400, "secret")
        self.assertEqual(str(missing.exception), "Укажите хост Plex.")

    def test_bridge_lists_sections_and_returns_error_json(self) -> None:
        kedr = KedrServer(("127.0.0.1", 0), JobStore())
        thread = threading.Thread(target=kedr.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(kedr.shutdown)
        self.addCleanup(kedr.server_close)
        base = f"http://127.0.0.1:{kedr.server_address[1]}"
        payload = json.dumps({
            "host": "127.0.0.1",
            "port": self.server.server_address[1],
            "token": "secret",
        }).encode()
        request = urllib.request.Request(
            base + "/api/plex/sections",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            body = json.loads(response.read().decode())
        self.assertEqual(body["sections"], [{"title": "Music", "key": 4}])
        bad = urllib.request.Request(
            base + "/api/plex/sections",
            data=json.dumps({"host": "127.0.0.1", "port": 1, "token": "secret"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(bad, timeout=5)
        self.assertEqual(caught.exception.code, 400)
        error = json.loads(caught.exception.read().decode())
        caught.exception.close()
        self.assertEqual(error["error"], "ConnectionRefusedError")

    def test_notify_plex_returns_status_or_exception_name(self) -> None:
        host = "127.0.0.1"
        port = self.server.server_address[1]
        self.assertEqual(notify_plex(host, port, "4", "secret"), "200")
        PlexHandler.status = 401
        self.assertEqual(notify_plex(host, port, "4", "wrong"), "401")
        PlexHandler.status = 404
        self.assertEqual(notify_plex(host, port, "9", "secret"), "404")
        self.assertEqual(notify_plex(host, 1, "4", "secret"), "ConnectionRefusedError")

    def test_notify_plex_times_out_after_five_seconds(self) -> None:
        def slow_urlopen(request, timeout=None):
            wait = 6 if timeout is None else min(6, timeout)
            time.sleep(wait)
            if timeout is None or timeout >= 6:
                raise AssertionError("urlopen waited without the 5 second timeout")
            raise TimeoutError("timed out")

        started = time.monotonic()
        with patch("kedr.library.urllib.request.urlopen", side_effect=slow_urlopen):
            result = notify_plex("127.0.0.1", 32400, "4", "secret")
        elapsed = time.monotonic() - started
        self.assertEqual(result, "TimeoutError")
        self.assertGreaterEqual(elapsed, 4.5)
        self.assertLess(elapsed, 5.8)

    def test_plex_rejects_dsd_output(self) -> None:
        plex = PlexTarget(enabled=True, section="4", token="secret")
        with self.assertRaises(KedrError) as dsf:
            require_plex_pcm("dsf", plex)
        self.assertEqual(str(dsf.exception), "Для Plex нужен PCM-формат.")
        with self.assertRaises(KedrError) as dff:
            require_plex_pcm("dff", plex)
        self.assertEqual(str(dff.exception), "Для Plex нужен PCM-формат.")
        require_plex_pcm("flac", plex)
        require_plex_pcm("dsf", PlexTarget(enabled=False))
        with TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "tone.dsf"
            write_tone_dsf(source, seconds=0.2, frequency=440)
            with self.assertRaises(KedrError) as caught:
                convert(str(source), str(root / "out"), EncodeSettings(format="dsf"), plex=plex)
            self.assertEqual(str(caught.exception), "Для Plex нужен PCM-формат.")
            self.assertFalse((root / "out").exists())

    def test_cli_plex_dsd_stops_before_writing(self) -> None:
        with TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "tone.dsf"
            write_tone_dsf(source, seconds=0.2, frequency=440)
            output = root / "out"
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kedr",
                    "convert",
                    str(source),
                    "-o",
                    str(output),
                    "--format",
                    "dsf",
                    "--plex",
                    "--plex-section",
                    "4",
                    "--plex-token",
                    "secret",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("Для Plex нужен PCM-формат.", completed.stderr)
            self.assertFalse(output.exists())
            self.assertEqual(PlexHandler.calls, [])

    def test_cli_plex_dry_run_prints_request_and_does_not_call(self) -> None:
        with TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "tone.dsf"
            write_tone_dsf(source, seconds=0.2, frequency=440)
            output = root / "out"
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kedr",
                    "convert",
                    str(source),
                    "-o",
                    str(output),
                    "--dry-run",
                    "--plex-dry-run",
                    "--plex-url",
                    self.url,
                    "--plex-section",
                    "4",
                    "--plex-token",
                    "secret-token-abc123",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn(f"GET {self.url}/library/sections/4/refresh", completed.stdout)
            self.assertIn("X-Plex-Token: ***abc123", completed.stdout)
            self.assertIn("Таймаут: 5 с", completed.stdout)
            self.assertIn("Запрос не отправлен.", completed.stdout)
            self.assertNotIn("secret-token-abc123", completed.stdout)
            self.assertEqual(PlexHandler.calls, [])
            self.assertFalse(output.exists())

    def test_convert_with_empty_token_or_section_skips_refresh(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed")
        settings = EncodeSettings(rate=44100, bits=16, lowpass=20000, compression=5)
        for token, section in (("", "4"), ("secret", ""), ("", "")):
            with self.subTest(token=token, section=section):
                PlexHandler.calls = []
                with TemporaryDirectory() as raw:
                    root = Path(raw)
                    source = root / "tone.dsf"
                    write_tone_dsf(source, seconds=0.2, frequency=440)
                    report = Capture()
                    folder, files = convert(
                        str(source),
                        str(root / "out"),
                        settings,
                        reporter=report,
                        plex=PlexTarget(
                            enabled=True,
                            url=self.url,
                            token=token,
                            section=section,
                        ),
                    )
                    self.assertTrue(folder.is_dir())
                    self.assertTrue(files[0].is_file())
                    self.assertEqual(PlexHandler.calls, [])
                    self.assertIn("альбом на месте, рескан можно запустить в Plex", report.messages)
