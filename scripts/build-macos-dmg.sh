#!/bin/bash
# Собирает dist/kedr-macos.dmg для релиза: окно Electron, Python, ffmpeg и sacd_extract.
# Только Apple Silicon (arm64). Подпись ad-hoc, без нотаризации Apple.
set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "dmg собирается на macOS." >&2
  exit 1
fi
if [[ "$(uname -m)" != "arm64" ]]; then
  echo "Скрипт собирает dmg для Apple Silicon (arm64). Сейчас: $(uname -m)." >&2
  exit 1
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"

for tool in curl tar rsync sips iconutil hdiutil otool install_name_tool codesign npm python3 shasum ffmpeg ffprobe; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Не найдено: $tool" >&2
    exit 1
  fi
done

if [[ ! -x "$ROOT/bin/sacd_extract" ]]; then
  "$ROOT/scripts/build-sacd-extract.sh"
fi
python3 "$ROOT/scripts/make_icon.py"

ICONSET="$ROOT/build/AppIcon.iconset"
rm -rf "$ICONSET"
mkdir -p "$ICONSET" "$ROOT/build"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" "$ROOT/kedr/web/icon.png" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" "$ROOT/kedr/web/icon.png" --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$ROOT/build/icon.icns"

STAGE="$ROOT/build/pack-resources"
rm -rf "$STAGE"
mkdir -p "$STAGE/licenses"
rsync -a --exclude '__pycache__' --exclude '*.pyc' "$ROOT/kedr/" "$STAGE/kedr/"

python3 "$ROOT/scripts/bundle_macho.py" --dest "$STAGE" \
  "$ROOT/bin/sacd_extract" \
  "$(command -v ffmpeg)" \
  "$(command -v ffprobe)"

if otool -L "$STAGE/bin/ffmpeg" "$STAGE/bin/ffprobe" "$STAGE/bin/sacd_extract" "$STAGE/lib/"*.dylib \
  | grep -E '/opt/homebrew|/usr/local'; then
  echo "В собранных бинарниках остались абсолютные пути Homebrew." >&2
  exit 1
fi

encoders="$(env PATH="/usr/bin:/bin" DYLD_LIBRARY_PATH="" "$STAGE/bin/ffmpeg" -hide_banner -encoders)"
if ! grep -q 'libmp3lame' <<<"$encoders"; then
  echo "В собранном ffmpeg нет libmp3lame." >&2
  exit 1
fi
if ! env PATH="/usr/bin:/bin" DYLD_LIBRARY_PATH="" "$STAGE/bin/ffmpeg" -hide_banner -h filter=aresample | grep -qi soxr; then
  echo "В собранном ffmpeg нет soxr." >&2
  exit 1
fi
env PATH="/usr/bin:/bin" DYLD_LIBRARY_PATH="" "$STAGE/bin/ffprobe" -version >/dev/null
env PATH="/usr/bin:/bin" DYLD_LIBRARY_PATH="" "$STAGE/bin/sacd_extract" -v >/dev/null

PY_TAG="20261210"
PY_NAME="cpython-3.12.16+${PY_TAG}-aarch64-apple-darwin-install_only_stripped.tar.gz"
PY_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PY_TAG}/${PY_NAME}"
CACHE="$ROOT/build/cache"
mkdir -p "$CACHE"
if [[ ! -f "$CACHE/$PY_NAME" ]]; then
  curl -fL --retry 3 -o "$CACHE/$PY_NAME.partial" "$PY_URL"
  mv "$CACHE/$PY_NAME.partial" "$CACHE/$PY_NAME"
fi
curl -fsSL -o "$CACHE/SHA256SUMS" "https://github.com/astral-sh/python-build-standalone/releases/download/${PY_TAG}/SHA256SUMS"
expected="$(grep -F "$PY_NAME" "$CACHE/SHA256SUMS" | awk '{print $1}' | head -1)"
actual="$(shasum -a 256 "$CACHE/$PY_NAME" | awk '{print $1}')"
if [[ -z "$expected" || "$expected" != "$actual" ]]; then
  echo "Контрольная сумма Python не сошлась." >&2
  echo "ожидалось: ${expected:-пусто}" >&2
  echo "получилось: $actual" >&2
  exit 1
fi
tar -xzf "$CACHE/$PY_NAME" -C "$STAGE"
PYTHONPATH="$STAGE" "$STAGE/python/bin/python3" -c 'import kedr; print(kedr.__version__)'

cp "$ROOT/LICENSE" "$STAGE/licenses/Kedr-MIT.txt"
SACD_COPYING="$ROOT/build/sacd-ripper/COPYING"
if [[ -f "$SACD_COPYING" ]]; then
  cp "$SACD_COPYING" "$STAGE/licenses/sacd-ripper-COPYING"
else
  curl -fsSL -o "$STAGE/licenses/sacd-ripper-COPYING" \
    "https://raw.githubusercontent.com/sacd-ripper/sacd-ripper/a3d981c935c3224217e2842cd492f9351106c81e/COPYING"
fi
FFMPEG_REAL="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$(command -v ffmpeg)")"
FFMPEG_ROOT="$(cd "$(dirname "$FFMPEG_REAL")/.." && pwd)"
cp "$FFMPEG_ROOT/COPYING.GPLv2" "$FFMPEG_ROOT/COPYING.GPLv3" "$FFMPEG_ROOT/LICENSE.md" "$STAGE/licenses/"
cat > "$STAGE/licenses/THIRD-PARTY.txt" << EOF
Кедр сам по себе под лицензией MIT (Kedr-MIT.txt).

В этот диск рядом положены отдельные программы:

sacd_extract
  Из sacd-ripper, GPL-2.0. Текст: sacd-ripper-COPYING.
  https://github.com/sacd-ripper/sacd-ripper
  Коммит: a3d981c935c3224217e2842cd492f9351106c81e

ffmpeg и ffprobe
  Сборка Homebrew со своими библиотеками, включая LAME и x264.
  Такая сборка распространяется под GPL. Тексты: COPYING.GPLv2, COPYING.GPLv3, LICENSE.md.
  https://ffmpeg.org/legal.html

Python
  CPython 3.12, сборка python-build-standalone (${PY_NAME}).
  https://github.com/astral-sh/python-build-standalone
  Лицензия PSF: https://docs.python.org/3/license.html
EOF

(cd "$ROOT" && npm install)
export CSC_IDENTITY_AUTO_DISCOVERY=false
(cd "$ROOT" && "$ROOT/node_modules/.bin/electron-builder" --mac --arm64)

DMG="$ROOT/dist/release/kedr-macos.dmg"
if [[ ! -f "$DMG" ]]; then
  echo "electron-builder не создал $DMG" >&2
  exit 1
fi
cp -f "$DMG" "$ROOT/dist/kedr-macos.dmg"

APP="$(find "$ROOT/dist/release" -type d -name '*.app' -maxdepth 2 | head -1)"
if [[ -z "$APP" ]]; then
  echo "Не найдено собранное .app" >&2
  exit 1
fi
PYTHONPATH="$APP/Contents/Resources" PYTHONDONTWRITEBYTECODE=1 "$APP/Contents/Resources/python/bin/python3" -c 'import kedr; print(kedr.__version__)'

echo "Готово: $ROOT/dist/kedr-macos.dmg"
