#!/usr/bin/env python3
"""Копирует Mach-O и библиотеки не из /usr/lib, переписывая пути на @loader_path."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


SYSTEM_PREFIXES = ("/usr/lib/", "/System/")


def dependencies(path: Path) -> list[str]:
    output = subprocess.check_output(["otool", "-L", str(path)], text=True)
    found: list[str] = []
    for line in output.splitlines()[1:]:
        text = line.strip()
        if not text:
            continue
        found.append(text.split(" (", 1)[0].strip())
    return found


def install_id(path: Path) -> str | None:
    output = subprocess.check_output(["otool", "-D", str(path)], text=True)
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if len(lines) < 2:
        return None
    return lines[1]


def _run(cmd: list[str]) -> None:
    subprocess.check_call(cmd)


class Bundle:
    def __init__(self, dest: Path) -> None:
        self.bin_dir = dest / "bin"
        self.lib_dir = dest / "lib"
        self.copied: dict[str, Path] = {}
        self._queued: set[Path] = set()
        if self.bin_dir.exists():
            shutil.rmtree(self.bin_dir)
        if self.lib_dir.exists():
            shutil.rmtree(self.lib_dir)
        self.bin_dir.mkdir(parents=True)
        self.lib_dir.mkdir(parents=True)

    def add_executable(self, src: Path) -> Path:
        if not src.is_file():
            raise SystemExit(f"Нет файла {src}")
        dest = self.bin_dir / src.name
        shutil.copy2(src.resolve(), dest)
        dest.chmod(0o755)
        return dest

    def ensure_lib(self, dep: str) -> Path:
        source = Path(dep)
        if not source.exists():
            raise SystemExit(f"Не найдена библиотека {dep}")
        real = source.resolve()
        key = str(real)
        existing = self.copied.get(key)
        if existing is not None:
            return existing
        dest = self.lib_dir / real.name
        if dest.exists():
            raise SystemExit(f"Две разные библиотеки называются {real.name}")
        shutil.copy2(real, dest)
        dest.chmod(0o755)
        self.copied[key] = dest
        return dest

    def relink(self, binary: Path, in_lib: bool) -> list[Path]:
        binary.chmod(0o755)
        deps = dependencies(binary)
        ident = install_id(binary) if in_lib else None
        if ident and not ident.startswith("@"):
            _run(["install_name_tool", "-id", f"@loader_path/{binary.name}", str(binary)])
        fresh: list[Path] = []
        for dep in deps:
            if ident and dep == ident:
                continue
            if dep.startswith(SYSTEM_PREFIXES):
                continue
            if dep.startswith("@"):
                raise SystemExit(f"{binary.name} зависит от {dep}. Такой путь скрипт не переписывает.")
            dest = self.ensure_lib(dep)
            relative = f"@loader_path/{dest.name}" if in_lib else f"@loader_path/../lib/{dest.name}"
            _run(["install_name_tool", "-change", dep, relative, str(binary)])
            if dest != binary and dest not in fresh and dest not in self._queued:
                fresh.append(dest)
        return fresh

    def sign_all(self, executables: list[Path]) -> None:
        for path in list(self.lib_dir.iterdir()) + executables:
            _run(["codesign", "--force", "--sign", "-", str(path)])

    def build(self, sources: list[Path]) -> None:
        executables = [self.add_executable(src) for src in sources]
        pending = list(executables)
        while pending:
            current = pending.pop(0)
            in_lib = current.parent == self.lib_dir
            for lib in self.relink(current, in_lib):
                self._queued.add(lib)
                pending.append(lib)
        self.sign_all(executables)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, required=True)
    parser.add_argument("binaries", nargs="+", type=Path)
    args = parser.parse_args()
    bundle = Bundle(args.dest)
    bundle.build(args.binaries)
    print(f"bin: {bundle.bin_dir}")
    print(f"lib: {len(list(bundle.lib_dir.iterdir()))} файлов в {bundle.lib_dir}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from exc
    except KeyboardInterrupt:
        sys.exit(130)
