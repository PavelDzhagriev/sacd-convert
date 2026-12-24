from __future__ import annotations

import threading
import time
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path

from kedr.library import PlexTarget, require_plex_pcm
from kedr.models import Cancelled, EncodeSettings, KedrError, Track, TrackSkipped
from kedr.naming import sanitize
from kedr.pipeline import Reporter, _preferred_area, convert, convert_loaded, preview
from kedr.probe import probe
from kedr.queuefile import coarse_status, write_log
from kedr.shelf import Album, album_label, discover, load_disc
from kedr.tools import ProcSlot

_AUDIO = {".flac", ".mp3", ".opus", ".m4a", ".aac", ".wav", ".dsf", ".dff"}


class Job(Reporter):
    def __init__(self) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.status = "running"
        self.phase_name = "prepare"
        self.message = "Читаю образ"
        self.percent = 0.0
        self._extract_percent = 0.0
        self.error: str | None = None
        self.output_dir = ""
        self.files: list[str] = []
        self.tracks: list[dict] = []
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.slot = ProcSlot()
        self._lock = threading.Lock()
        self._skip: set[int] = set()
        self._current: int | None = None
        self._log: Path | None = None
        self.profile = ""
        self.library_note = ""
        self.kind = "convert"
        self._source = ""
        self.albums: list[dict] = []
        self._skip_albums: set[int] = set()
        self._album_index: int | None = None
        self._spectra: dict[int, dict[int, str]] = {}

    def seed(self, tracks: list[Track]) -> None:
        with self._lock:
            self._skip.clear()
            self._current = None
            self.tracks = [
                {
                    "number": track.number,
                    "title": track.title,
                    "status": "pending",
                    "percent": 0,
                    "path": None,
                    "error": None,
                }
                for track in tracks
            ]

    def seed_albums(self, albums: list[Album]) -> None:
        with self._lock:
            self.albums = [
                {
                    "index": index,
                    "label": album.label,
                    "source": album.source,
                    "status": "pending",
                    "path": None,
                    "error": None,
                }
                for index, album in enumerate(albums)
            ]

    def phase(self, phase: str, message: str) -> None:
        with self._lock:
            if phase == "done" and self.kind == "batch":
                self.message = message
                return
            if phase == "library":
                if self.library_note.startswith("library:") and not message.startswith("library:"):
                    message = f"{self.library_note}. {message}"
                self.library_note = message
            self.phase_name = phase
            self.message = message
            if phase == "encode":
                self._extract_percent = 100
            self._recompute()

    def extract_percent(self, value: float) -> None:
        with self._lock:
            self._extract_percent = value
            self.phase_name = "extract"
            self._recompute()

    def track(
        self,
        number: int,
        status: str,
        percent: float | None = None,
        path: str | None = None,
        error: str | None = None,
    ) -> None:
        with self._lock:
            found = next((item for item in self.tracks if item["number"] == number), None)
            if found is None:
                found = {
                    "number": number,
                    "title": "",
                    "status": status,
                    "percent": 0,
                    "path": None,
                    "error": None,
                }
                self.tracks.append(found)
            found["status"] = status
            if percent is not None:
                found["percent"] = round(percent, 1)
            if path:
                found["path"] = path
            if error:
                found["error"] = error
            if status == "skipped":
                found["error"] = None
            if status == "done" and path and Path(path).suffix.lower() in _AUDIO:
                album = 0 if self._album_index is None else self._album_index
                self._spectra.setdefault(album, {})[int(number)] = path
            self._recompute()
            snapshot = self._log_payload()
        self._store_log(snapshot)

    def should_stop(self) -> bool:
        return self.stop.is_set()

    def wait_turn(self) -> None:
        announced = False
        while self.paused.is_set():
            if self.stop.is_set():
                raise Cancelled()
            if not announced:
                with self._lock:
                    self.phase_name = "paused"
                    self.message = "Пауза. Текущая дорожка допишется."
                announced = True
            time.sleep(0.2)

    def should_skip(self, number: int) -> bool:
        with self._lock:
            return number in self._skip

    def skipping_current(self) -> bool:
        with self._lock:
            return self._current is not None and self._current in self._skip

    def next_track(self, waiting: list[Track]) -> Track | None:
        by_number = {track.number: track for track in waiting}
        with self._lock:
            order = [item["number"] for item in self.tracks]
        for number in order:
            track = by_number.get(number)
            if track is not None and not self.should_skip(number):
                return track
        return None

    def begin_track(self, number: int) -> None:
        with self._lock:
            self._current = number

    def end_track(self) -> None:
        with self._lock:
            self._current = None

    def bind_log(self, folder: Path, profile: str = "") -> None:
        with self._lock:
            self._log = folder / ".kedr-queue.json"
            self.profile = profile
            self.output_dir = str(folder)
            snapshot = self._log_payload()
        self._store_log(snapshot)

    def set_paused(self, value: bool) -> None:
        if value:
            self.paused.set()
            with self._lock:
                self.phase_name = "paused"
                self.message = "Пауза. Текущая дорожка допишется."
            return
        self.paused.clear()
        with self._lock:
            if self.phase_name == "paused":
                self.phase_name = "encode"
                self.message = "Продолжаю"

    def should_skip_album(self, index: int) -> bool:
        with self._lock:
            return index in self._skip_albums

    def begin_album(self, index: int) -> None:
        with self._lock:
            self._album_index = index

    def end_album(self) -> None:
        with self._lock:
            self._album_index = None

    def rename_album(self, index: int, label: str) -> None:
        with self._lock:
            if label and 0 <= index < len(self.albums):
                self.albums[index]["label"] = label

    def mark_album(self, index: int, status: str, error: str | None = None, folder: str = "") -> None:
        with self._lock:
            item = self.albums[index]
            item["status"] = status
            item["error"] = error
            if folder:
                item["path"] = folder
            words = {
                "running": "пишу",
                "done": "готово",
                "skipped": "пропуск",
                "error": "ошибка",
            }
            self.message = f"{item['label']}: {words.get(status, status)}"
            if error:
                self.message = f"{item['label']}: {error}"
            self._recompute()

    def request_skip_album(self, index: int) -> None:
        with self._lock:
            if index < 0 or index >= len(self.albums):
                raise KedrError("В очереди нет такого альбома.")
            if self.albums[index]["status"] in {"done", "skipped", "error"}:
                raise KedrError("Этот альбом уже завершён.")
            self._skip_albums.add(index)
            current = self._album_index == index
            if current:
                for item in self.tracks:
                    if item["status"] not in {"done", "skipped", "error"}:
                        self._skip.add(int(item["number"]))
        if current:
            self.slot.kill()

    def request_skip(self, number: int) -> None:
        with self._lock:
            found = next((item for item in self.tracks if item["number"] == number), None)
            if found is None:
                raise KedrError("На диске нет такой дорожки.")
            if found["status"] in {"done", "skipped", "error"}:
                raise KedrError("Эта дорожка уже завершена.")
            self._skip.add(number)
            current = self._current
        if current == number:
            self.slot.kill()

    def move(self, number: int, direction: int) -> None:
        if direction not in (-1, 1):
            raise KedrError("Сдвиг очереди: −1 или 1.")
        with self._lock:
            index = next((pos for pos, item in enumerate(self.tracks) if item["number"] == number), None)
            if index is None:
                raise KedrError("На диске нет такой дорожки.")
            target = index + direction
            if target < 0 or target >= len(self.tracks):
                return
            current = self.tracks[index]
            neighbor = self.tracks[target]
            blocked = {"done", "skipped", "error", "encoding"}
            if current["status"] in blocked or neighbor["status"] in blocked:
                raise KedrError("Эту дорожку уже нельзя передвинуть.")
            self.tracks[index], self.tracks[target] = neighbor, current
            snapshot = self._log_payload()
        self._store_log(snapshot)

    def finish(self, output_dir: Path, files: list[Path]) -> None:
        with self._lock:
            self.status = "done"
            self.phase_name = "done"
            self.percent = 100
            self.output_dir = str(output_dir)
            self.files = [str(path) for path in files]
            for item in self.tracks:
                if item["status"] == "encoding":
                    item["status"] = "done"
                    item["percent"] = 100
            statuses = [item["status"] for item in self.tracks]
            if statuses and all(status == "skipped" for status in statuses):
                self.message = "Все дорожки пропущены"
            elif any(status == "error" for status in statuses):
                self.message = "Готово, часть дорожек с ошибкой"
            else:
                self.message = "Готово"
            if self.library_note:
                self.message = f"{self.message}. {self.library_note}"
            snapshot = self._log_payload()
        self._store_log(snapshot)

    def fail(self, message: str) -> None:
        with self._lock:
            self.status = "error"
            self.phase_name = "error"
            self.message = message
            self.error = message
            snapshot = self._log_payload()
        self._store_log(snapshot)

    def mark_cancelled(self) -> None:
        with self._lock:
            self.status = "cancelled"
            self.phase_name = "cancelled"
            self.message = "Остановлено"
            snapshot = self._log_payload()
        self._store_log(snapshot)

    def cancel(self) -> None:
        self.stop.set()
        self.slot.kill()

    def relocate(self, source: Path, dest: Path) -> None:
        with self._lock:
            self._log = dest / ".kedr-queue.json"
            self.output_dir = str(dest)
            for item in self.tracks:
                item["path"] = _moved(item.get("path"), source, dest)
            for bucket in self._spectra.values():
                for number, path in list(bucket.items()):
                    moved = _moved(path, source, dest)
                    if moved:
                        bucket[number] = moved
            snapshot = self._log_payload()
        self._store_log(snapshot)

    def attach_spectrum(self, readings: list) -> None:
        with self._lock:
            album = 0 if self._album_index is None else self._album_index
            bucket = self._spectra.setdefault(album, {})
            by_path = {item.get("path"): item["number"] for item in self.tracks}
            for reading in readings:
                number = by_path.get(getattr(reading, "path", None))
                spectrum = str(getattr(reading, "spectrum", "") or "")
                if number is None or not spectrum:
                    continue
                bucket[int(number)] = spectrum

    def spectrum_file(self, album: int, number: int) -> Path | None:
        with self._lock:
            raw = self._spectra.get(album, {}).get(number)
        if not raw:
            return None
        try:
            resolved = Path(raw).resolve()
        except OSError:
            return None
        if resolved.suffix.lower() not in _AUDIO or not resolved.is_file():
            return None
        return resolved

    def snapshot(self) -> dict:
        with self._lock:
            album = 0 if self._album_index is None else self._album_index
            ready = self._spectra.get(album, {})
            tracks = []
            for item in self.tracks:
                copy = dict(item)
                copy["spectrum"] = item["number"] in ready
                tracks.append(copy)
            return {
                "id": self.id,
                "status": self.status,
                "phase": self.phase_name,
                "message": self.message,
                "percent": round(self.percent, 1),
                "error": self.error,
                "output_dir": self.output_dir,
                "paused": self.paused.is_set(),
                "kind": self.kind,
                "profile": self.profile,
                "library_note": self.library_note,
                "album": self._album_index,
                "files": list(self.files),
                "tracks": tracks,
                "albums": [dict(item) for item in self.albums],
                "spectra": {str(key): sorted(value) for key, value in self._spectra.items()},
            }

    def _log_payload(self) -> dict | None:
        if self._log is None:
            return None
        return {
            "source": self._source,
            "profile": self.profile,
            "updated": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "tracks": [
                {
                    "number": item["number"],
                    "title": item.get("title") or "",
                    "status": coarse_status(str(item["status"])),
                    "path": item.get("path"),
                    "error": item.get("error"),
                }
                for item in self.tracks
            ],
        }

    def _store_log(self, payload: dict | None) -> None:
        path = self._log
        if payload is None or path is None or not path.parent.is_dir():
            return
        try:
            write_log(path, payload)
        except OSError:
            return

    def finish_batch(self, output_dir: str, files: list[Path]) -> None:
        with self._lock:
            self.status = "done"
            self.phase_name = "done"
            self.percent = 100
            self.output_dir = output_dir
            self.files = [str(path) for path in files]
            failed = [item for item in self.albums if item["status"] == "error"]
            skipped = [item for item in self.albums if item["status"] == "skipped"]
            if failed:
                self.message = "Готово, часть альбомов с ошибкой"
            elif skipped and len(skipped) == len(self.albums):
                self.message = "Все альбомы пропущены"
            else:
                self.message = "Готово"
            if self.library_note:
                self.message = f"{self.message}. {self.library_note}"

    def _recompute(self) -> None:
        if self.kind == "batch" and self.albums and self.phase_name != "done":
            count = len(self.albums)
            done = sum(1 for item in self.albums if item["status"] in {"done", "skipped", "error"})
            part = 0.0
            if self.tracks:
                progressed = 0.0
                for item in self.tracks:
                    if item["status"] in {"done", "skipped", "error"}:
                        progressed += 1
                    elif item["status"] == "encoding":
                        progressed += float(item["percent"] or 0) / 100
                part = progressed / len(self.tracks)
            self.percent = min(99, 100 * (done + part) / count)
            return
        if self.phase_name == "done":
            self.percent = 100
            return
        count = len(self.tracks) or 1
        if self.phase_name == "extract":
            self.percent = min(40, self._extract_percent * 0.4)
            return
        progressed = 0.0
        for item in self.tracks:
            if item["status"] in {"done", "skipped", "error"}:
                progressed += 1
            elif item["status"] == "encoding":
                progressed += float(item["percent"] or 0) / 100
        if self.phase_name == "encode":
            self.percent = min(99, 40 + 60 * progressed / count)
        else:
            self.percent = min(99, 100 * progressed / count)


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def add(self, job: Job) -> None:
        with self._lock:
            self._jobs[job.id] = job
            if len(self._jobs) > 40:
                stale = [key for key, item in self._jobs.items() if item.status != "running"]
                for key in stale[:-12]:
                    del self._jobs[key]

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def any_running(self) -> bool:
        with self._lock:
            return any(item.status == "running" for item in self._jobs.values())


def launch(
    store: JobStore,
    source: str,
    output_dir: str,
    settings: EncodeSettings,
    mode: str,
    track_numbers: list[int] | None,
    *,
    cover: str = "",
    tags: dict | None = None,
    musicbrainz: bool = False,
    profile: str = "",
    plex: PlexTarget | None = None,
    server_folder: str = "",
) -> Job:
    settings.validate()
    require_plex_pcm(settings.format, plex)
    _check_cover(cover)
    chosen, area_mode = _choose(source, mode, track_numbers)
    job = Job()
    job.kind = "convert"
    job._source = source
    job.profile = profile
    job.seed(chosen)
    store.add(job)

    def run() -> None:
        try:
            folder, files = convert(
                source,
                output_dir,
                settings,
                mode=area_mode,
                track_numbers=[track.number for track in chosen],
                reporter=job,
                stop=job.stop,
                slot=job.slot,
                cover=cover,
                tags=tags,
                musicbrainz=musicbrainz,
                profile=profile,
                plex=plex,
                server_folder=server_folder,
            )
            job.finish(folder, files)
        except Cancelled:
            job.mark_cancelled()
        except KedrError as exc:
            job.fail(str(exc))
        except Exception as exc:
            traceback.print_exc()
            job.fail(f"Сбой преобразования: {exc}")

    threading.Thread(target=run, name=f"kedr-{job.id}", daemon=True).start()
    return job


def launch_preview(
    store: JobStore,
    source: str,
    output_dir: str,
    settings: EncodeSettings,
    mode: str,
    track_number: int,
    *,
    cover: str = "",
    tags: dict | None = None,
    musicbrainz: bool = False,
) -> Job:
    settings.validate()
    if store.any_running():
        raise KedrError("Сначала дождитесь текущей задачи.")
    _check_cover(cover)
    chosen, area_mode = _choose(source, mode, [track_number])
    job = Job()
    job.kind = "preview"
    job._source = source
    job.seed(chosen[:1])
    store.add(job)

    def run() -> None:
        try:
            folder, files = preview(
                source,
                output_dir,
                settings,
                mode=area_mode,
                track_number=chosen[0].number,
                reporter=job,
                stop=job.stop,
                slot=job.slot,
                cover=cover,
                tags=tags,
                musicbrainz=musicbrainz,
            )
            job.finish(folder, files)
        except Cancelled:
            job.mark_cancelled()
        except KedrError as exc:
            job.fail(str(exc))
        except Exception as exc:
            traceback.print_exc()
            job.fail(f"Сбой преобразования: {exc}")

    threading.Thread(target=run, name=f"kedr-preview-{job.id}", daemon=True).start()
    return job


def launch_batch(
    store: JobStore,
    source: str,
    output_dir: str,
    settings: EncodeSettings,
    *,
    cover: str = "",
    tags: dict | None = None,
    musicbrainz: bool = False,
    profile: str = "",
    plex: PlexTarget | None = None,
    server_folder: str = "",
) -> Job:
    settings.validate()
    require_plex_pcm(settings.format, plex)
    _check_cover(cover)
    albums = discover(source)
    job = Job()
    job.kind = "batch"
    job._source = source
    job.profile = profile
    job.seed_albums(albums)
    store.add(job)

    def run() -> None:
        _run_shelf(job, albums, output_dir, settings, cover, tags, musicbrainz, profile, plex, server_folder)

    threading.Thread(target=run, name=f"kedr-batch-{job.id}", daemon=True).start()
    return job


def _run_shelf(
    job: Job,
    albums: list[Album],
    output_dir: str,
    settings: EncodeSettings,
    cover: str,
    tags: dict | None,
    musicbrainz: bool,
    profile: str,
    plex: PlexTarget | None = None,
    server_folder: str = "",
) -> None:
    written: list[Path] = []
    try:
        for index, album in enumerate(albums):
            job.wait_turn()
            if job.stop.is_set():
                raise Cancelled()
            if job.should_skip_album(index):
                job.mark_album(index, "skipped")
                _skip_log(output_dir, album, profile)
                continue
            job.mark_album(index, "running")
            job.begin_album(index)
            try:
                disc = load_disc(album)
                job.rename_album(index, album_label(album, disc))
                job.seed(_preferred_area(disc).tracks)
                folder, files = convert_loaded(
                    disc,
                    output_dir,
                    settings,
                    reporter=job,
                    stop=job.stop,
                    slot=job.slot,
                    cover=cover,
                    tags=tags,
                    musicbrainz=musicbrainz,
                    profile=profile,
                    plex=plex,
                    server_folder=server_folder,
                )
                written.extend(files)
                status = "skipped" if job.should_skip_album(index) else "done"
                job.mark_album(index, status, folder=str(folder))
            except Cancelled:
                raise
            except TrackSkipped:
                job.mark_album(index, "skipped")
            except KedrError as exc:
                if job.should_skip_album(index):
                    job.mark_album(index, "skipped")
                else:
                    job.mark_album(index, "error", str(exc))
            finally:
                job.end_album()
        job.finish_batch(output_dir, written)
    except Cancelled:
        job.mark_cancelled()
    except Exception as exc:
        traceback.print_exc()
        job.fail(f"Сбой преобразования: {exc}")


def _moved(path: str | None, source: Path, dest: Path) -> str | None:
    if not path:
        return path
    current = Path(path)
    try:
        relative = current.relative_to(source)
    except ValueError:
        return path
    return str(dest / relative)


def _skip_log(output_dir: str, album: Album, profile: str) -> None:
    folder = Path(output_dir).expanduser() / sanitize(album.label, "Альбом")
    write_log(
        folder / ".kedr-queue.json",
        {
            "source": album.source,
            "profile": profile,
            "updated": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "album": "skipped",
            "tracks": [],
        },
    )


def _choose(source: str, mode: str, track_numbers: list[int] | None) -> tuple[list[Track], str]:
    disc = probe(source)
    area = disc.areas[0] if disc.kind != "iso" else disc.area(mode)
    if not track_numbers:
        chosen = list(area.tracks)
    else:
        by_number = {track.number: track for track in area.tracks}
        missing = [number for number in track_numbers if number not in by_number]
        if missing:
            listed = ", ".join(str(number) for number in sorted(set(missing)))
            raise KedrError(f"На диске нет дорожек: {listed}.")
        chosen = []
        seen: set[int] = set()
        for number in track_numbers:
            if number in seen:
                continue
            seen.add(number)
            chosen.append(by_number[number])
    if not chosen:
        raise KedrError("Не выбрано ни одной дорожки.")
    return chosen, area.mode


def _check_cover(cover: str) -> None:
    if not cover.strip():
        return
    path = Path(cover.strip()).expanduser()
    if not path.is_file():
        raise KedrError(f"Обложка не найдена: {path}")
    if path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
        raise KedrError("Обложка: JPEG или PNG.")
