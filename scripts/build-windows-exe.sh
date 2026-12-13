#!/bin/bash
# Собирает dist/kedr-windows.exe на macOS: установщик для Windows 10/11 x64.
# Подпись нет. SmartScreen при первом запуске спросит подтверждение.
set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "Установщик Windows этот скрипт собирает на macOS." >&2
  exit 1
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"

for tool in curl tar unzip git cmake python3 npm shasum; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Не найдено: $tool" >&2
    exit 1
  fi
done
if ! command -v x86_64-w64-mingw32-gcc >/dev/null 2>&1; then
  echo "Ставлю mingw-w64, чтобы собрать sacd_extract.exe."
  HOMEBREW_NO_AUTO_UPDATE=1 brew install mingw-w64
fi

python3 "$ROOT/scripts/make_icon.py"
cp "$ROOT/kedr/web/icon.png" "$ROOT/build/icon.png"

CACHE="$ROOT/build/cache"
PREFIX="$ROOT/build/mingw-prefix"
STAGE="$ROOT/build/pack-resources"
mkdir -p "$CACHE" "$ROOT/build"

PY_NAME="cpython-3.12.16+20261210-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
PY_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261210/${PY_NAME}"
PY_SHA="5039be67784d9dbe0f4b91bca9a7031d1b0ad3b79cf36ce5798553fbdc3b41bb"
FF_NAME="ffmpeg-9.1-full_build-shared.zip"
FF_URL="https://github.com/GyanD/codexffmpeg/releases/download/9.1/${FF_NAME}"
FF_SHA="d010a19b78d5eae62dca8d4c7f195acd56dae8ed6fb85f72821edd9437da2898"
XML_NAME="libxml2-2.13.8.tar.xz"
XML_URL="https://download.gnome.org/sources/libxml2/2.13/${XML_NAME}"
XML_SHA="277294cb33119ab71b2bc81f2f445e9bc9435b893ad15bb2cd2b0e859a0ee84a"
ICONV_NAME="libiconv-1.18.tar.gz"
ICONV_URL="https://ftp.gnu.org/gnu/libiconv/${ICONV_NAME}"
ICONV_SHA="3b08f5f4f9b4eb82f151a7040bfd6fe6c6fb922efe4b1659c66ea933276965e8"

fetch() {
  local url="$1" dest="$2" expected="$3" actual
  if [[ -f "$dest" ]]; then
    actual="$(shasum -a 256 "$dest" | awk '{print $1}')"
    if [[ "$actual" == "$expected" ]]; then
      return
    fi
    rm -f "$dest"
  fi
  curl -fL --retry 3 -o "$dest.partial" "$url"
  mv "$dest.partial" "$dest"
  actual="$(shasum -a 256 "$dest" | awk '{print $1}')"
  if [[ "$actual" != "$expected" ]]; then
    echo "Контрольная сумма не сошлась: $dest" >&2
    exit 1
  fi
}

fetch "$PY_URL" "$CACHE/$PY_NAME" "$PY_SHA"
fetch "$FF_URL" "$CACHE/$FF_NAME" "$FF_SHA"
fetch "$XML_URL" "$CACHE/$XML_NAME" "$XML_SHA"
fetch "$ICONV_URL" "$CACHE/$ICONV_NAME" "$ICONV_SHA"

is_system_dll() {
  case "$1" in
    kernel32.dll|kernelbase.dll|ntdll.dll|user32.dll|gdi32.dll|advapi32.dll|shell32.dll|ole32.dll|oleaut32.dll|\
    ws2_32.dll|wsock32.dll|msvcrt.dll|ucrtbase.dll|sechost.dll|rpcrt4.dll|crypt32.dll|bcrypt.dll|shlwapi.dll|\
    version.dll|imm32.dll|setupapi.dll|winmm.dll|normaliz.dll|comdlg32.dll|iphlpapi.dll|dbghelp.dll|psapi.dll|\
    userenv.dll|wldap32.dll|mswsock.dll|nsi.dll|dnsapi.dll|mpr.dll)
      return 0
      ;;
    api-ms-win-*)
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

bundle_dlls() {
  local exe="$1" dest="$2"
  local -a queue=("$exe")
  local current name lower src
  while [[ ${#queue[@]} -gt 0 ]]; do
    current="${queue[0]}"
    if [[ ${#queue[@]} -eq 1 ]]; then
      queue=()
    else
      queue=("${queue[@]:1}")
    fi
    while IFS= read -r name; do
      [[ -z "$name" ]] && continue
      lower="$(printf '%s' "$name" | tr '[:upper:]' '[:lower:]')"
      if is_system_dll "$lower"; then
        continue
      fi
      if [[ -f "$dest/$name" ]]; then
        continue
      fi
      src=""
      while IFS= read -r candidate; do
        src="$candidate"
        break
      done < <(find "$(brew --prefix mingw-w64)" -iname "$name" -type f -print)
      if [[ -z "$src" ]]; then
        echo "Нет $name, он нужен для $(basename "$current")." >&2
        exit 1
      fi
      cp "$src" "$dest/$name"
      queue+=("$dest/$name")
    done < <(x86_64-w64-mingw32-objdump -p "$current" | sed -n 's/.*DLL Name: //p')
  done
}

require_local_dlls() {
  local exe="$1" dir="$2" name lower
  while IFS= read -r name; do
    [[ -z "$name" ]] && continue
    lower="$(printf '%s' "$name" | tr '[:upper:]' '[:lower:]')"
    if is_system_dll "$lower"; then
      continue
    fi
    if [[ ! -f "$dir/$name" ]]; then
      echo "$exe зависит от $name, файла рядом нет." >&2
      exit 1
    fi
  done < <(x86_64-w64-mingw32-objdump -p "$exe" | sed -n 's/.*DLL Name: //p')
}

if [[ ! -f "$PREFIX/lib/libiconv.a" || ! -f "$PREFIX/lib/libxml2.a" ]]; then
  rm -rf "$ROOT/build/libiconv-1.18" "$ROOT/build/libxml2-2.13.8" "$PREFIX"
  mkdir -p "$PREFIX"
  tar -xzf "$CACHE/$ICONV_NAME" -C "$ROOT/build"
  (
    cd "$ROOT/build/libiconv-1.18"
    env -u LDFLAGS -u CPPFLAGS -u CFLAGS -u PKG_CONFIG_PATH \
      CC=x86_64-w64-mingw32-gcc AR=x86_64-w64-mingw32-ar RANLIB=x86_64-w64-mingw32-ranlib \
      ./configure --host=x86_64-w64-mingw32 --prefix="$PREFIX" --enable-static --disable-shared
    make -j"$(sysctl -n hw.ncpu)"
    make install
  )
  tar -xJf "$CACHE/$XML_NAME" -C "$ROOT/build"
  (
    cd "$ROOT/build/libxml2-2.13.8"
    env -u LDFLAGS -u CPPFLAGS -u CFLAGS -u PKG_CONFIG_PATH \
      CC=x86_64-w64-mingw32-gcc AR=x86_64-w64-mingw32-ar RANLIB=x86_64-w64-mingw32-ranlib \
      CPPFLAGS="-I$PREFIX/include" LDFLAGS="-L$PREFIX/lib" \
      ./configure --host=x86_64-w64-mingw32 --prefix="$PREFIX" \
        --enable-static --disable-shared --without-python --without-lzma --without-zlib \
        --with-iconv="$PREFIX"
    make -j"$(sysctl -n hw.ncpu)"
    make install
  )
fi

PIN="a3d981c935c3224217e2842cd492f9351106c81e"
SRC="$ROOT/build/sacd-ripper"
if [[ ! -d "$SRC/.git" ]]; then
  git clone --depth 1 https://github.com/sacd-ripper/sacd-ripper.git "$SRC"
fi
git -C "$SRC" fetch --depth 1 origin "$PIN"
git -C "$SRC" checkout --force --detach "$PIN"
python3 - "$SRC/tools/sacd_extract/CMakeLists.txt" "$PREFIX" << 'PY'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
prefix = sys.argv[2]
text = path.read_text()
text = text.replace(" `xml2-config --cflags --libs`", "")
old = "-lpthread -lws2_32 -liconv -lxml2 -static"
new = f"-static -L{prefix}/lib -lxml2 -liconv -lpthread -lws2_32 -lbcrypt"
if old not in text:
    raise SystemExit("Не нашёл строку линковки sacd_extract.")
text = text.replace(old, new, 1)
needle = "find_package(LibXml2 REQUIRED)\n"
include = "include_directories(${LIBXML2_INCLUDE_DIR})\n"
if needle in text and include not in text:
    text = text.replace(needle, needle + include, 1)
path.write_text(text)
PY

SYSROOT="$(x86_64-w64-mingw32-gcc -print-sysroot)"
BUILD="$ROOT/build/sacd-extract-mingw"
rm -rf "$BUILD"
(
  cd "$SRC"
  PKG_CONFIG_PATH="" PKG_CONFIG_LIBDIR="$PREFIX/lib/pkgconfig" \
  cmake -S "$SRC/tools/sacd_extract" -B "$BUILD" \
    -DCMAKE_SYSTEM_NAME=Windows \
    -DCMAKE_SYSTEM_PROCESSOR=x86_64 \
    -DCMAKE_C_COMPILER=x86_64-w64-mingw32-gcc \
    -DCMAKE_RC_COMPILER=x86_64-w64-mingw32-windres \
    -DCMAKE_FIND_ROOT_PATH="${PREFIX};${SYSROOT}" \
    -DCMAKE_FIND_ROOT_PATH_MODE_PROGRAM=NEVER \
    -DCMAKE_FIND_ROOT_PATH_MODE_LIBRARY=ONLY \
    -DCMAKE_FIND_ROOT_PATH_MODE_INCLUDE=ONLY \
    -DCMAKE_PREFIX_PATH="$PREFIX" \
    -DLIBXML2_INCLUDE_DIR="$PREFIX/include/libxml2" \
    -DLIBXML2_LIBRARY="$PREFIX/lib/libxml2.a" \
    -DLIBXML2_LIBRARIES="$PREFIX/lib/libxml2.a" \
    -DCMAKE_C_FLAGS="-std=gnu17 -fpermissive -DLIBXML_STATIC -I$PREFIX/include/libxml2 -I$PREFIX/include" \
    -DCMAKE_EXE_LINKER_FLAGS="-L$PREFIX/lib" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5
  cmake --build "$BUILD" -j"$(sysctl -n hw.ncpu)"
)
EXTRACTOR=""
while IFS= read -r candidate; do
  EXTRACTOR="$candidate"
  break
done < <(find "$BUILD" -type f -name 'sacd_extract.exe' -print)
if [[ -z "$EXTRACTOR" ]]; then
  echo "Сборка не создала sacd_extract.exe." >&2
  exit 1
fi

rm -rf "$STAGE"
mkdir -p "$STAGE/bin" "$STAGE/lib" "$STAGE/licenses"
cp "$EXTRACTOR" "$STAGE/bin/sacd_extract.exe"
bundle_dlls "$STAGE/bin/sacd_extract.exe" "$STAGE/bin"
file "$STAGE/bin/sacd_extract.exe" | grep -q 'PE32+'

FF_UNPACK="$ROOT/build/ffmpeg-win"
rm -rf "$FF_UNPACK"
unzip -q "$CACHE/$FF_NAME" -d "$FF_UNPACK"
FF_BIN=""
while IFS= read -r candidate; do
  FF_BIN="$candidate"
  break
done < <(find "$FF_UNPACK" -type d -name bin -print)
if [[ -z "$FF_BIN" ]]; then
  echo "В архиве ffmpeg нет каталога bin." >&2
  exit 1
fi
cp "$FF_BIN"/*.dll "$FF_BIN/ffmpeg.exe" "$FF_BIN/ffprobe.exe" "$STAGE/bin/"
require_local_dlls "$STAGE/bin/ffmpeg.exe" "$STAGE/bin"
require_local_dlls "$STAGE/bin/ffprobe.exe" "$STAGE/bin"
if ! grep -a -q 'libmp3lame' "$STAGE/bin"/avcodec-*.dll; then
  echo "В ffmpeg для Windows нет libmp3lame." >&2
  exit 1
fi
if ! grep -a -q 'soxr' "$STAGE/bin"/avfilter-*.dll "$STAGE/bin"/swresample-*.dll "$STAGE/bin"/avcodec-*.dll; then
  echo "В ffmpeg для Windows нет soxr." >&2
  exit 1
fi

tar -xzf "$CACHE/$PY_NAME" -C "$STAGE"
python_exe="$STAGE/python/python.exe"
if [[ ! -f "$python_exe" ]]; then
  echo "В архиве Python нет python.exe." >&2
  exit 1
fi
shopt -s nullglob
for pth in "$STAGE/python/"*._pth; do
  printf '%s\n' "." "Lib" "DLLs" "import site" > "$pth"
done
shopt -u nullglob
require_local_dlls "$python_exe" "$STAGE/python"

rsync -a --exclude '__pycache__' --exclude '*.pyc' "$ROOT/kedr/" "$STAGE/kedr/"
cp "$ROOT/LICENSE" "$STAGE/licenses/Kedr-MIT.txt"
SACD_COPYING="$SRC/COPYING"
if [[ -f "$SACD_COPYING" ]]; then
  cp "$SACD_COPYING" "$STAGE/licenses/sacd-ripper-COPYING"
fi
found_ffmpeg_license=0
while IFS= read -r license; do
  cp "$license" "$STAGE/licenses/ffmpeg-$(basename "$license")"
  found_ffmpeg_license=1
done < <(find "$FF_UNPACK" -maxdepth 2 -type f \( -iname 'LICENSE*' -o -iname 'COPYING*' \))
if [[ "$found_ffmpeg_license" -eq 0 ]]; then
  cellar=""
  while IFS= read -r candidate; do
    cellar="$candidate"
    break
  done < <(find /opt/homebrew/Cellar/ffmpeg -maxdepth 2 -name 'COPYING.GPLv2' -print 2>/dev/null || true)
  if [[ -n "$cellar" ]]; then
    cp "$(dirname "$cellar")/COPYING.GPLv2" "$(dirname "$cellar")/COPYING.GPLv3" "$STAGE/licenses/"
  fi
fi
cat > "$STAGE/licenses/THIRD-PARTY.txt" << EOF
Кедр сам по себе под лицензией MIT (Kedr-MIT.txt).

В установщик рядом положены отдельные программы:

sacd_extract.exe
  Из sacd-ripper, GPL-2.0. Текст: sacd-ripper-COPYING.
  https://github.com/sacd-ripper/sacd-ripper
  Коммит: ${PIN}

ffmpeg и ffprobe
  Сборка Gyan ffmpeg 9.1 full shared. Кодеки, включая LAME, внутри DLL.
  Такая сборка распространяется под GPL.
  https://github.com/GyanD/codexffmpeg/releases/tag/9.1
  https://www.gnu.org/licenses/gpl-2.0.html

Python
  CPython 3.12, сборка python-build-standalone (${PY_NAME}).
  https://github.com/astral-sh/python-build-standalone
  Лицензия PSF: https://docs.python.org/3/license.html
EOF

(cd "$ROOT" && npm install)
export CSC_IDENTITY_AUTO_DISCOVERY=false
(cd "$ROOT" && "$ROOT/node_modules/.bin/electron-builder" --win --x64)

EXE="$ROOT/dist/release/kedr-windows.exe"
if [[ ! -f "$EXE" ]]; then
  echo "electron-builder не создал $EXE" >&2
  find "$ROOT/dist/release" -maxdepth 2 -name '*.exe' >&2 || true
  exit 1
fi
cp -f "$EXE" "$ROOT/dist/kedr-windows.exe"
UNPACKED="$ROOT/dist/release/win-unpacked"
for need in \
  "$UNPACKED/Kedr.exe" \
  "$UNPACKED/resources/python/python.exe" \
  "$UNPACKED/resources/bin/ffmpeg.exe" \
  "$UNPACKED/resources/bin/ffprobe.exe" \
  "$UNPACKED/resources/bin/sacd_extract.exe" \
  "$UNPACKED/resources/kedr/__main__.py"
do
  if [[ ! -f "$need" ]]; then
    echo "В установщике нет $need" >&2
    exit 1
  fi
done
echo "Готово: $ROOT/dist/kedr-windows.exe"
