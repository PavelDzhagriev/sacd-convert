"""JSON очереди рядом с альбомом. Запись атомарная: временный файл и rename."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path


def coarse_status(status: str) -> str:
    if status in {"extracting", "encoding", "running"}:
        return "running"
    if status in {"pending", "done", "skipped", "error"}:
        return status
    return "pending"


def write_log(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(blob)
    # На Windows rename падает, если файл на миг держит антивирус или проводник.
    last: OSError | None = None
    for attempt in range(3):
        try:
            os.replace(temporary, path)
            return
        except OSError as exc:
            last = exc
            if attempt == 2:
                break
            time.sleep(0.05 * (attempt + 1))
    assert last is not None
    raise last
