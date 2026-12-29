"""Справка CLI: разделы для kedr help и примеры для --help."""

from __future__ import annotations

from kedr.models import KedrError

ROOT_EPILOG = """
Примеры:
  python3 -m kedr
  python3 -m kedr serve --open
  python3 -m kedr info "/path/Album.iso"
  python3 -m kedr convert "/path/Album.iso" -o ~/Music
  python3 -m kedr help
  python3 -m kedr help convert
"""

CONVERT_EPILOG = """
Примеры:
  python3 -m kedr convert "/path/Album.iso" -o ~/Music
  python3 -m kedr convert "/path/Album.iso" -o ~/Music --profile hifi-cd
  python3 -m kedr convert "/path/Album.iso" -o ~/Music --format mp3 --bitrate 320
  python3 -m kedr convert "/path/Album.iso" -o ~/Music --mode multi --tracks 1,2,4
  python3 -m kedr convert "/path/Album.iso" -o ~/Music --server-folder ~/Music/Server
  python3 -m kedr convert "/path/Album.iso" -o ~/Music --plex --plex-token TOKEN --plex-section 4
  python3 -m kedr convert "/path/Album.iso" -o ~/Music --dry-run

Папка альбома появляется целиком: сначала запись во временную папку, затем имя «Исполнитель — Альбом».
Если такое имя уже есть, Кедр добавляет (2), (3) и дальше.
Для Plex нужен PCM: FLAC, MP3, Opus или AAC.
"""

_TOPICS = {
    "": """Кедр переводит SACD ISO, DSF и DFF в FLAC, MP3, Opus, AAC, DSF или DFF.

Разделы:
  kedr help start      с чего начать
  kedr help window     окно
  kedr help convert    преобразование
  kedr help formats    форматы
  kedr help folders    папки и имена
  kedr help server     папка сервера, Plex и Roon
  kedr help commands   список команд

Подробности флагов: kedr convert --help
""",
    "start": """С чего начать

1. Проверьте инструменты: python3 -m kedr tools
2. Откройте окно: python3 -m kedr serve --open
   или сразу преобразуйте файл:
   python3 -m kedr convert "/path/Album.iso" -o ~/Music
3. Оглавление без записи: python3 -m kedr info "/path/Album.iso"
4. Оценка без записи: python3 -m kedr convert "/path/Album.iso" -o ~/Music --dry-run

SACD ISO читает отдельная программа sacd_extract. DSF и DFF открывает ffmpeg.
""",
    "window": """Окно

python3 -m kedr
python3 -m kedr serve --open

Выберите файл или полку, нажмите «Прочитать», отметьте дорожки, выберите формат и папку.
«Проверить и оценить» ничего не пишет. «Преобразовать» пишет альбом.
Знак ? рядом с полем открывает короткую справку.
""",
    "convert": """Преобразование

python3 -m kedr convert SOURCE -o ПАПКА

SOURCE — SACD ISO, DSF, DFF или папка с такими файлами для batch.
-o — папка, внутри которой появится альбом.

Полезные флаги:
  --profile hifi-96|hifi-cd|phone-opus|phone-aac|archive|archive-dsf|archive-dff
  --format flac|mp3|opus|aac|dsf|dff
  --mode stereo|multi
  --surround side|back
  --layout 5.1(side)|5.1|5.0(side)|5.0
  --gapless
  --tracks 3,1,2
  --dry-run
  --server-folder ПАПКА
  --plex --plex-token TOKEN --plex-section KEY

--surround выбирает между 5.1(side)/5.0(side) и 5.1/5.0 (back). Если задан --layout, он перекрывает --surround.

--gapless пишет альбом как один непрерывный поток и режет его по стартам дорожек. Для живых концертов, опер и миксов, где дорожки идут без паузы. Только FLAC. Треки обрабатываются по очереди, выбор дорожек не действует — берётся вся зона.

Пока альбом пишется, в целевой папке его ещё нет. Готовая папка появляется сразу целиком.
""",
    "formats": """Форматы

FLAC — без потерь, PCM. По умолчанию 176,4 кГц, 24 бит, срез 40 кГц.
MP3, Opus, AAC — с потерями, только моно и стерео.
DSF и DFF — исходный DSD без перевода в PCM.

Профиль подставляет формат и качество. Флаги --format, --rate, --bits и --bitrate могут их заменить.

Для Plex нужен PCM-формат. DSF и DFF Plex не принимает.

Многоканал (5.0, 5.1, 7.1) пишется только в FLAC. Частота для него: 88,2, 176,4 или 352,8 кГц.
Раскладка в метаданных: по умолчанию 5.1(side), маска 0x60F. Флаг --surround back даёт 5.1 (маска 0x3F).

Если surround-каналы не звучат или звучат не из тех колонок, сначала переключите --surround side|back и повторите.
Переключение не меняет качество и не переставляет каналы: меняется только метка раскладки в метаданных FLAC.

Бесшовный режим (--gapless) убирает щелчки на стыках дорожек непрерывного альбома: единый поток, нарезка по стартам дорожек.
Чтобы пауз не было и при проигрывании, нужен плеер с gapless playback.
""",
    "folders": """Папки и имена

Локально альбом кладётся в «Исполнитель — Альбом».
Дорожки: «01 Название.flac». Рядом cover.jpg и levels.txt.

Если такая папка уже есть, новая получит суффикс (2), (3) и дальше. Старая папка не перезаписывается.

Папка сервера (--server-folder) получает копию как Исполнитель/Альбом,
с дорожками «01 - Название» и cover.jpg.
""",
    "server": """Сервер

--server-folder копирует готовый альбом в указанную папку. Сам сервер на этом шаге не вызывается.
Так удобно отдать альбом Roon: достаточно watched folder.

--plex после записи может скопировать альбом в --plex-library и попросить Plex обновить секцию.
Нужны --plex-token и обычно --plex-section. --plex-dry-run печатает запрос и не отправляет его.
Если Plex не ответит, альбом останется на диске и появится в библиотеке при следующем сканировании, автоматическом или ручном.

Для Plex нужен PCM-формат.
""",
    "commands": """Команды

  kedr                 открыть локальное окно
  kedr serve           то же, можно указать --port и --open
  kedr info SOURCE     оглавление
  kedr convert         записать альбом
  kedr check           оценить и проверить, без записи
  kedr batch           все ISO и DSF в папке
  kedr preview         фрагмент одной дорожки
  kedr tools           ffmpeg и sacd_extract
  kedr help [раздел]   эта справка
""",
}

_ALIASES = {
    "окно": "window",
    "преобразование": "convert",
    "форматы": "formats",
    "папки": "folders",
    "сервер": "server",
    "команды": "commands",
    "начало": "start",
}


def help_text(topic: str = "") -> str:
    key = _ALIASES.get(topic.strip().lower(), topic.strip().lower())
    text = _TOPICS.get(key)
    if text is None:
        known = ", ".join(name for name in _TOPICS if name)
        raise KedrError(f"Нет такого раздела справки: {topic}. Есть: {known}.")
    return text.strip() + "\n"
