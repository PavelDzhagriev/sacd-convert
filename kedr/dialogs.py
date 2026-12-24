from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from kedr.models import KedrError


class DialogUnavailable(KedrError):
    pass


_PROMPTS = {
    "ru": {
        "file": "Выберите SACD ISO или DSF",
        "folder": "Папка для альбомов",
        "shelf": "Папка с дисками",
        "image": "Обложка альбома",
        "filter": "SACD и DSD",
    },
    "en": {
        "file": "Choose a SACD ISO or DSF",
        "folder": "Album folder",
        "shelf": "Folder of discs",
        "image": "Album cover",
        "filter": "SACD and DSD",
    },
}


def _script(kind: str, locale: str) -> str:
    prompt = _PROMPTS[locale][{"iso": "file", "folder": "folder", "image": "image", "shelf": "shelf"}[kind]]
    if kind in {"folder", "shelf"}:
        body = f'set picked to choose folder with prompt "{prompt}"'
    elif kind == "image":
        body = f'set picked to choose file with prompt "{prompt}" of type {{"public.jpeg", "public.png"}}'
    else:
        body = f'set picked to choose file with prompt "{prompt}"'
    return f"""
try
    {body}
    return POSIX path of picked
on error
    return ""
end try
"""


def choose(kind: str, locale: str = "ru") -> str | None:
    if kind not in {"iso", "folder", "image", "shelf"}:
        raise KedrError("Неизвестный диалог.")
    lang = locale if locale in _PROMPTS else "en"
    if sys.platform == "darwin":
        return _osascript(_script(kind, lang))
    if os.environ.get("DISPLAY") and shutil.which("zenity"):
        return _zenity(kind, lang)
    raise DialogUnavailable(
        "Окно выбора файла доступно в настольном приложении. Вставьте путь вручную."
    )


def reveal(raw: str) -> None:
    path = Path(raw).expanduser().resolve()
    if not path.exists():
        raise KedrError("Этой папки уже нет.")
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
        return
    if sys.platform == "win32":
        os.startfile(path)
        return
    opener = shutil.which("xdg-open")
    if opener and os.environ.get("DISPLAY"):
        subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    raise DialogUnavailable("Открыть папку из этой среды нельзя. Путь есть в строке результата.")


def _osascript(script: str) -> str | None:
    completed = subprocess.run(
        ["osascript"],
        input=script,
        text=True,
        capture_output=True,
        check=False,
    )
    path = (completed.stdout or "").strip()
    if not path:
        return None
    return path


def _zenity(kind: str, locale: str) -> str | None:
    title = _PROMPTS[locale][{"iso": "file", "folder": "folder", "image": "image", "shelf": "shelf"}[kind]]
    cmd = ["zenity", "--file-selection", f"--title={title}"]
    if kind in {"folder", "shelf"}:
        cmd.append("--directory")
    elif kind == "image":
        cmd.extend(["--file-filter=JPEG, PNG | *.jpg *.jpeg *.png *.JPG *.JPEG *.PNG"])
    else:
        label = _PROMPTS[locale]["filter"]
        cmd.extend([f"--file-filter={label} | *.iso *.ISO *.dsf *.DSF *.dff *.DFF"])
    completed = subprocess.run(cmd, check=False, capture_output=True, text=True)
    path = (completed.stdout or "").strip()
    if completed.returncode != 0 or not path:
        return None
    return path
