(function () {
  const TEXT = {
    ru: {
      title: "Кедр — SACD в FLAC, MP3, Opus или AAC",
      eyebrow: "Утилита для macOS",
      eyebrowDesktop: "Настольное приложение",
      healthChecking: "Проверяю инструменты…",
      healthUnreachable: "Не удалось спросить инструменты",
      healthReadySoxr: "Готов к работе",
      healthReady: "Готов к работе",
      healthMissing: "Нет {tools}. {hint}",
      hintMac: "Выполните scripts/install-macos.sh — скрипт поставит ffmpeg и соберёт sacd_extract.",
      hintWin: "Выполните scripts/install-windows.ps1 — скрипт поставит ffmpeg и соберёт sacd_extract.",
      hintOther: "Соберите extractor скриптом scripts/build-sacd-extract.sh и поставьте ffmpeg.",
      isoPlaceholder: "SACD ISO, DSF или папка",
      filePath: "Путь к файлу",
      pickFile: "Файл",
      pickShelf: "Полка",
      readDisc: "Прочитать",
      toc: "Оглавление",
      discEmptyTitle: "Диск ещё не прочитан",
      discEmptyCopy: "Выберите образ или уже извлечённый DSF.",
      untitled: "Без названия",
      unknownArtist: "Исполнитель не указан",
      tracksTitle: "Дорожки",
      tracksPending: "Появятся после чтения диска.",
      selectAll: "Все",
      reveal: "Открыть папку",
      leadFlac: "176,4 кГц и срез 40 кГц для DSD64.",
      leadMp3: "LAME, не выше 48 кГц.",
      leadOpus: "Opus, 48 кГц.",
      leadAac: "AAC, не выше 48 кГц.",
      leadHifi96: "FLAC 96 кГц, 24 бит. Запас по частоте без архивного размера.",
      leadHifiCd: "FLAC 44,1 кГц, 16 бит. Совместимо с большинством плееров.",
      leadPhoneOpus: "Opus 320 кбит/с. Много альбомов на телефоне.",
      leadPhoneAac: "AAC 256 кбит/с, если плеер не знает Opus.",
      leadArchive: "FLAC 352,8 кГц, 24 бит. Максимум из DSD64.",
      listen: "Куда слушать",
      listenHint: "Профиль подставляет формат. Ниже его можно поправить.",
      listenHifi: "Hi-Fi плеер",
      listenPhone: "Смартфон",
      listenArchive: "Архив",
      variant: "Вариант",
      variantHifi96: "24/96",
      variantHifiCd: "16/44,1",
      variantOpus: "Opus 320",
      variantAac: "AAC 256",
      variantArchive: "352,8/24",
      askListen: "Куда будете слушать? Профиль справа подставит настройки.",
      format: "Формат",
      sampleRate: "Частота",
      bitDepth: "Разрядность",
      bitrate: "Битрейт, кбит/с",
      lowpass: "Срез шума",
      compression: "Сжатие FLAC",
      saveTo: "Куда сохранить",
      folderPath: "Папка для альбомов",
      pickFolder: "Папка",
      tagArtist: "Исполнитель",
      tagAlbum: "Альбом",
      cover: "Обложка",
      coverPlaceholder: "cover.jpg",
      coverPath: "Файл обложки",
      pickCover: "Обложка",
      musicbrainz: "Дополнить пустые теги из MusicBrainz",
      musicbrainzHint: "Файлы не отправляются. Запрос в MusicBrainz — название альбома и исполнитель — уходит только если галочка включена.",
      opusCover: "Opus в этом ffmpeg не принимает вложенную обложку. Звук запишется полностью.",
      convert: "Преобразовать в {format}",
      check: "Проверить и оценить",
      pause: "Пауза",
      resume: "Продолжить",
      cancel: "Остановить",
      skip: "Пропустить",
      previewTrack: "30 с",
      moveUp: "Выше",
      moveDown: "Ниже",
      queueHint: "Порядок строк — порядок очереди. Пауза ждёт следующую дорожку.",
      shelfHint: "Пауза и пропуск действуют на альбом.",
      statusMeasure: "Считаю громкость",
      saveInside: "Папка сохранения совпадает с источником. Файлы лягут рядом с ним.",
      settingsLine: "{rate}{extra} · срез {lowpass} → {folder}",
      editSettings: "Изменить",
      hideSettings: "Скрыть настройки",
      play: "Слушать",
      previous: "Предыдущая",
      next: "Следующая",
      volume: "Громкость",
      position: "Место в дорожке",
      playerEmpty: "Дорожка ещё не выбрана",
      spectrumOf: "Спектр · {title}",
      shelfTitle: "Полка",
      shelfSummary: "{albums} альб., {tracks} дор., около {size}. Подозрительных файлов: {suspicious}.",
      skipAlbum: "Пропустить альбом",
      spectrum: "Спектр",
      spectrumIdle: "Курсор: время, частота и уровень. Щелчок ставит бегунок.",
      spectrumFail: "Не удалось построить спектр.",
      gainLossy: "Для Opus, AAC и MP3 метки громкости не пишутся: измерение лежит в levels.txt.",
      mp3Blocked: "MP3, Opus и AAC не вмещают 5.1. Выберите FLAC или стереозону.",
      noLame: "В ffmpeg нет LAME, MP3 записать не получится.",
      noOpus: "В ffmpeg нет libopus.",
      noAac: "В ffmpeg нет кодировщика AAC.",
      checkOk: "Структура в порядке.",
      previewDone: "Фрагмент готов. {dir}",
      requestFailed: "Запрос не прошёл",
      needPath: "Вставьте путь к SACD ISO или DSF.",
      needSource: "Нельзя начать: образ или полка ещё не прочитаны.",
      needOutput: "Нельзя начать: не выбрана папка, куда сохранить.",
      needTracks: "Нельзя начать: не отмечена ни одна дорожка.",
      outPlaceholder: "Выберите папку",
      doneLine: "Готово, {files}. {dir}",
      stopped: "Остановлено. Уже записанные файлы остались в папке.",
      tracksMeta: "{label} · {count} дор. · {time}",
      estimateMp3: "Около {size} на {count} дор. Постоянный битрейт {bitrate} кбит/с.",
      estimateLossy: "Около {size} на {count} дор. Ориентир {bitrate} кбит/с.",
      estimateFlac: "Около {size} на {count} дор. Оценка до сжатия FLAC, с запасом.",
      fileOne: "{count} файл",
      fileFew: "{count} файла",
      fileMany: "{count} файлов",
      khz: "кГц",
      off: "Выкл",
      bits: "{n} бит",
      kb: "КБ",
      mb: "МБ",
      gb: "ГБ",
      statusPending: "Ждёт",
      statusExtracting: "Извлечение",
      statusEncoding: "Запись",
      statusDone: "Готово",
      statusError: "Ошибка",
      statusSkipped: "Пропуск",
      statusRunning: "Идёт",
      stereo: "Стерео",
      multichannel: "Многоканальный",
      channelCount: "{n} кан.",
      language: "Язык",
      andWord: "и",
    },
    en: {
      title: "Kedr — SACD to FLAC, MP3, Opus, or AAC",
      eyebrow: "macOS utility",
      eyebrowDesktop: "Desktop app",
      healthChecking: "Checking tools…",
      healthUnreachable: "Could not reach the tools",
      healthReadySoxr: "Ready",
      healthReady: "Ready",
      healthMissing: "Missing {tools}. {hint}",
      hintMac: "Run scripts/install-macos.sh to install ffmpeg and build sacd_extract.",
      hintWin: "Run scripts/install-windows.ps1 to install ffmpeg and build sacd_extract.",
      hintOther: "Build the extractor with scripts/build-sacd-extract.sh and install ffmpeg.",
      isoPlaceholder: "SACD ISO, DSF, or a folder",
      filePath: "File path",
      pickFile: "File",
      pickShelf: "Shelf",
      readDisc: "Read",
      toc: "Contents",
      discEmptyTitle: "No disc yet",
      discEmptyCopy: "Choose an image or an extracted DSF.",
      untitled: "Untitled",
      unknownArtist: "Artist unknown",
      tracksTitle: "Tracks",
      tracksPending: "They appear after the disc is read.",
      selectAll: "All",
      reveal: "Show folder",
      leadFlac: "176.4 kHz and a 40 kHz lowpass for DSD64.",
      leadMp3: "LAME, no higher than 48 kHz.",
      leadOpus: "Opus at 48 kHz.",
      leadAac: "AAC, no higher than 48 kHz.",
      leadHifi96: "FLAC 96 kHz, 24-bit. Headroom without an archive-sized file.",
      leadHifiCd: "FLAC 44.1 kHz, 16-bit. Plays on most hi-fi players.",
      leadPhoneOpus: "Opus at 320 kbps. More albums on a phone.",
      leadPhoneAac: "AAC at 256 kbps, when the player has no Opus.",
      leadArchive: "FLAC 352.8 kHz, 24-bit. The DSD64 maximum.",
      listen: "Where you listen",
      listenHint: "A profile fills in the format. You can still edit it below.",
      listenHifi: "Hi-Fi player",
      listenPhone: "Phone",
      listenArchive: "Archive",
      variant: "Variant",
      variantHifi96: "24/96",
      variantHifiCd: "16/44.1",
      variantOpus: "Opus 320",
      variantAac: "AAC 256",
      variantArchive: "352.8/24",
      askListen: "Where will you listen? A profile on the right fills in the settings.",
      format: "Format",
      sampleRate: "Sample rate",
      bitDepth: "Bit depth",
      bitrate: "Bitrate, kbps",
      lowpass: "Lowpass",
      compression: "FLAC compression",
      saveTo: "Save to",
      folderPath: "Album folder",
      pickFolder: "Folder",
      tagArtist: "Artist",
      tagAlbum: "Album",
      cover: "Cover",
      coverPlaceholder: "cover.jpg",
      coverPath: "Cover file",
      pickCover: "Cover",
      musicbrainz: "Fill empty tags from MusicBrainz",
      musicbrainzHint: "Files stay on this machine. A MusicBrainz request, with the album and artist names, goes out only when this box is checked.",
      opusCover: "Opus in this ffmpeg does not accept an embedded cover. The audio is still written in full.",
      convert: "Convert to {format}",
      check: "Check and estimate",
      pause: "Pause",
      resume: "Resume",
      cancel: "Stop",
      skip: "Skip",
      previewTrack: "30 s",
      moveUp: "Up",
      moveDown: "Down",
      queueHint: "Row order is the queue order. Pause waits for the next track.",
      shelfHint: "Pause and skip apply to the album.",
      statusMeasure: "Measuring loudness",
      saveInside: "The save folder is the source. Files will land beside it.",
      settingsLine: "{rate}{extra} · lowpass {lowpass} → {folder}",
      editSettings: "Edit",
      hideSettings: "Hide settings",
      play: "Play",
      previous: "Previous",
      next: "Next",
      volume: "Volume",
      position: "Position in the track",
      playerEmpty: "No track chosen yet",
      spectrumOf: "Spectrum · {title}",
      shelfTitle: "Shelf",
      shelfSummary: "{albums} albums, {tracks} tracks, about {size}. Suspicious files: {suspicious}.",
      skipAlbum: "Skip album",
      spectrum: "Spectrum",
      spectrumIdle: "Hover for time, frequency and level. Click moves the playhead.",
      spectrumFail: "Could not draw the spectrum.",
      gainLossy: "Opus, AAC, and MP3 do not get loudness tags. The reading is in levels.txt.",
      mp3Blocked: "MP3, Opus, and AAC cannot hold 5.1. Choose FLAC or the stereo area.",
      noLame: "This ffmpeg has no LAME, so MP3 cannot be written.",
      noOpus: "This ffmpeg has no libopus.",
      noAac: "This ffmpeg has no AAC encoder.",
      checkOk: "The structure looks fine.",
      previewDone: "Preview ready. {dir}",
      requestFailed: "The request failed",
      needPath: "Enter a path to a SACD ISO or a DSF.",
      needSource: "Cannot start: read an image or a shelf first.",
      needOutput: "Cannot start: choose a folder to save into.",
      needTracks: "Cannot start: no track is selected.",
      outPlaceholder: "Choose a folder",
      doneLine: "Done, {files}. {dir}",
      stopped: "Stopped. Files already written remain in the folder.",
      tracksMeta: "{label} · {count} tracks · {time}",
      estimateMp3: "About {size} for {count} tracks. Constant bitrate {bitrate} kbps.",
      estimateLossy: "About {size} for {count} tracks. Around {bitrate} kbps.",
      estimateFlac: "About {size} for {count} tracks. A rough size before FLAC compression.",
      fileOne: "{count} file",
      fileFew: "{count} files",
      fileMany: "{count} files",
      khz: "kHz",
      off: "Off",
      bits: "{n}-bit",
      kb: "KB",
      mb: "MB",
      gb: "GB",
      statusPending: "Waiting",
      statusExtracting: "Extracting",
      statusEncoding: "Writing",
      statusDone: "Done",
      statusError: "Error",
      statusSkipped: "Skipped",
      statusRunning: "Running",
      stereo: "Stereo",
      multichannel: "Multichannel",
      channelCount: "{n} ch",
      language: "Language",
      andWord: "and",
    },
  };

  const SERVER = {
    "Не выбрано ни одной дорожки.": "No tracks selected.",
    "MP3 хранит только моно и стерео. Для многоканальной зоны выберите FLAC.": "MP3 holds only mono and stereo. Choose FLAC for the multichannel area.",
    "В ffmpeg нет кодировщика LAME. На Mac: brew reinstall ffmpeg.": "This ffmpeg has no LAME encoder. On a Mac: brew reinstall ffmpeg.",
    "Укажите папку, куда сохранить файлы.": "Choose a folder for the files.",
    "Папка назначения оказалась файлом.": "The destination is a file, not a folder.",
    "sacd_extract не создал DSF.": "sacd_extract did not create a DSF.",
    "Читаю образ": "Reading the disc",
    "Готово": "Done",
    "Остановлено": "Stopped",
    "DSD-файл уже извлечён": "The DSD file is already extracted",
    "Извлекаю DSD из образа": "Extracting DSD from the image",
    "На этом диске нет стереофонической зоны.": "This disc has no stereo area.",
    "На этом диске нет многоканальной зоны.": "This disc has no multichannel area.",
    "Формат: FLAC или MP3.": "Format must be FLAC or MP3.",
    "Формат: FLAC, MP3, Opus или AAC.": "Format must be FLAC, MP3, Opus, or AAC.",
    "Для FLAC частота: 88,2, 176,4 или 352,8 кГц.": "FLAC sample rate must be 88.2, 176.4, or 352.8 kHz.",
    "Для FLAC частота: 44,1, 88,2, 96, 176,4 или 352,8 кГц.": "FLAC sample rate must be 44.1, 88.2, 96, 176.4, or 352.8 kHz.",
    "Для Opus частота 48 кГц.": "Opus sample rate must be 48 kHz.",
    "Битрейт Opus: 128, 192, 256 или 320 кбит/с.": "Opus bitrate must be 128, 192, 256, or 320 kbps.",
    "Для AAC частота 44,1 или 48 кГц.": "AAC sample rate must be 44.1 or 48 kHz.",
    "Битрейт AAC: 128, 192, 256 или 320 кбит/с.": "AAC bitrate must be 128, 192, 256, or 320 kbps.",
    "MP3, Opus и AAC хранят только моно и стерео. Для многоканальной зоны выберите FLAC.": "MP3, Opus, and AAC hold only mono and stereo. Choose FLAC for the multichannel area.",
    "В ffmpeg нет кодировщика Opus. На Mac: brew reinstall ffmpeg.": "This ffmpeg has no Opus encoder. On a Mac: brew reinstall ffmpeg.",
    "В ffmpeg нет кодировщика AAC.": "This ffmpeg has no AAC encoder.",
    "Обложка: JPEG или PNG.": "Cover art must be JPEG or PNG.",
    "Для фрагмента выберите одну дорожку.": "Choose one track for the preview.",
    "Для фрагмента укажите одну дорожку: --tracks 1": "Pass one track for the preview: --tracks 1",
    "В дорожке нечего нарезать.": "There is nothing in this track to cut.",
    "Сначала дождитесь текущей задачи.": "Wait for the current task to finish.",
    "Эта дорожка уже завершена.": "This track is already finished.",
    "Эту дорожку уже нельзя передвинуть.": "This track can no longer be moved.",
    "Сдвиг очереди: −1 или 1.": "Queue move must be −1 or 1.",
    "На диске нет такой дорожки.": "That track is not on the disc.",
    "Пауза. Текущая дорожка допишется.": "Paused. The current track will finish.",
    "Продолжаю": "Resuming",
    "Считаю громкость": "Measuring loudness",
    "Все дорожки пропущены": "Every track was skipped",
    "Готово, часть дорожек с ошибкой": "Done, some tracks failed",
    "Файл пустой или не записался.": "The file is empty or was not written.",
    "В файле нет звука.": "The file has no audio.",
    "Длина файла не сходится с дорожкой.": "The file length does not match the track.",
    "Не удалось проверить готовый файл.": "The finished file could not be checked.",
    "Размер DSF не сходится с заголовком.": "The DSF size does not match its header.",
    "В DSF нет блока fmt.": "The DSF has no fmt block.",
    "Файл не похож на DSF.": "This file does not look like a DSF.",
    "В заголовке DSF странное число каналов.": "The DSF header has an unexpected channel count.",
    "В заголовке DSF слишком низкая частота DSD.": "The DSF header sample rate is too low.",
    "В заголовке DSF нулевая длина.": "The DSF header says the length is zero.",
    "DSF короче, чем обещает счётчик сэмплов.": "The DSF is shorter than its sample count.",
    "Свободного места меньше, чем займёт результат.": "There is less free space than the result needs.",
    "Разрядность FLAC: 16 или 24 бита.": "FLAC bit depth must be 16 or 24.",
    "Сжатие FLAC — от 0 до 8.": "FLAC compression must be from 0 to 8.",
    "Для MP3 частота 44,1 или 48 кГц. Выше MPEG не хранит.": "MP3 sample rate must be 44.1 or 48 kHz. MPEG does not store anything higher.",
    "Битрейт MP3: 128, 192, 256 или 320 кбит/с.": "MP3 bitrate must be 128, 192, 256, or 320 kbps.",
    "Частота среза должна быть от 0 до 80 кГц.": "The lowpass must be from 0 to 80 kHz.",
    "Срез выше частоты Найквиста для выбранной дискретизации. Уменьшите срез или поднимите частоту.": "The lowpass is above the Nyquist frequency for this sample rate. Lower the lowpass or raise the rate.",
    "Не найден ffmpeg. На Mac: brew install ffmpeg. Без него DSD не во что переводить: FLAC хранит PCM.": "ffmpeg was not found. On a Mac: brew install ffmpeg. DSD has to become PCM before it can be stored as FLAC.",
    "Не найден ffmpeg. На Windows выполните scripts/install-windows.ps1. Без него DSD не во что переводить: FLAC хранит PCM.": "ffmpeg was not found. On Windows, run scripts/install-windows.ps1. DSD has to become PCM before it can be stored as FLAC.",
    "Не найден ffmpeg. Поставьте пакет ffmpeg. Без него DSD не во что переводить: FLAC хранит PCM.": "ffmpeg was not found. Install the ffmpeg package. DSD has to become PCM before it can be stored as FLAC.",
    "Не найден ffprobe. Он ставится вместе с ffmpeg.": "ffprobe was not found. It is installed together with ffmpeg.",
    "Не найден sacd_extract. На Mac выполните scripts/install-macos.sh — скрипт соберёт его из sacd-ripper. Обычный ffmpeg образ SACD не читает.": "sacd_extract was not found. On a Mac, run scripts/install-macos.sh. It builds the tool from sacd-ripper. Ordinary ffmpeg cannot read a SACD image.",
    "Не найден sacd_extract. На Windows выполните scripts/install-windows.ps1 — скрипт соберёт его из sacd-ripper. Обычный ffmpeg образ SACD не читает.": "sacd_extract was not found. On Windows, run scripts/install-windows.ps1. It builds the tool from sacd-ripper. Ordinary ffmpeg cannot read a SACD image.",
    "Не найден sacd_extract. Соберите его скриптом scripts/build-sacd-extract.sh из sacd-ripper. Обычный ffmpeg образ SACD не читает.": "sacd_extract was not found. Build it with scripts/build-sacd-extract.sh from sacd-ripper. Ordinary ffmpeg cannot read a SACD image.",
    "Укажите путь к SACD ISO или DSF.": "Enter a path to a SACD ISO or a DSF.",
    "Нужен файл, а не папка.": "A file is required, not a folder.",
    "В папке нет SACD ISO и DSF.": "The folder has no SACD ISO or DSF files.",
    "Укажите папку с дисками или один файл.": "Enter a folder of discs, or one file.",
    "Нужен образ SACD (.iso), файл DSF или папка с ними.": "A SACD image (.iso), a DSF file, or a folder of them is required.",
    "В очереди нет такого альбома.": "That album is not in the queue.",
    "Этот альбом уже завершён.": "This album is already finished.",
    "Готово, часть альбомов с ошибкой": "Done, some albums failed",
    "Все альбомы пропущены": "Every album was skipped",
    "Не удалось измерить громкость и пики.": "Loudness and peaks could not be measured.",
    "Не удалось построить спектрограмму.": "The spectrogram could not be drawn.",
    "ffmpeg не сообщил громкость EBU R128.": "ffmpeg did not report an EBU R128 loudness.",
    "ffmpeg не сообщил пик.": "ffmpeg did not report a peak.",
    "Не удалось записать метки громкости.": "The loudness tags could not be written.",
    "Нужен образ SACD (.iso) или файл DSD (.dsf).": "A SACD image (.iso) or a DSD file (.dsf) is required.",
    "Не удалось прочитать образ. Файл не похож на SACD ISO или sacd_extract не смог его открыть.": "Could not read the image. It does not look like a SACD ISO, or sacd_extract could not open it.",
    "ffprobe слишком долго читал файл.": "ffprobe took too long to read the file.",
    "ffmpeg не смог прочитать этот DSD-файл.": "ffmpeg could not read this DSD file.",
    "ffmpeg вернул непонятный ответ.": "ffmpeg returned a response that could not be read.",
    "В файле нет звуковой дорожки.": "The file has no audio track.",
    "Файл не похож на SACD ISO. Кедр читает образы Super Audio CD, не обычные CD, DVD или Blu-ray ISO.": "This file does not look like a SACD ISO. Kedr reads Super Audio CD images, not ordinary CD, DVD, or Blu-ray ISOs.",
    "sacd_extract не смог вывести текст в UTF-8. Нужна локаль UTF-8.": "sacd_extract could not print text as UTF-8. A UTF-8 locale is required.",
    "В выводе sacd_extract нет дорожек. Проверьте, что это полный образ SACD ISO.": "sacd_extract printed no tracks. Check that this is a complete SACD ISO.",
    "Слишком большой запрос.": "The request is too large.",
    "Не удалось разобрать запрос.": "The request could not be read.",
    "Список дорожек должен быть массивом номеров.": "The track list must be an array of numbers.",
    "Номера дорожек начинаются с 1.": "Track numbers start at 1.",
    "Неизвестный диалог.": "Unknown dialog.",
    "Окно выбора файла доступно в настольном приложении. Вставьте путь вручную.": "The file dialog is available in the desktop app. Paste the path instead.",
    "Этой папки уже нет.": "That folder is no longer there.",
    "Открыть папку из этой среды нельзя. Путь есть в строке результата.": "This environment cannot open the folder. The path is in the result line.",
    "Нет такой страницы.": "No such page.",
    "Задача не найдена.": "The job was not found.",
    "Проверьте числа в настройках.": "Check the numbers in the settings.",
    "Нет такого запроса.": "No such request.",
    "Файл интерфейса не найден.": "The interface file was not found.",
  };

  const PATTERNS = [
    [/^Файл не найден: ([\s\S]+)$/, (match) => `File not found: ${match[1]}`],
    [/^Папка не найдена: ([\s\S]+)$/, (match) => `Folder not found: ${match[1]}`],
    [/^(\d+) альб\., (\d+) дор\., около (.+)\. Подозрительных файлов: (\d+)\.$/, (match) => `${match[1]} albums, ${match[2]} tracks, about ${match[3]}. Suspicious files: ${match[4]}.`],
    [/^На диске нет дорожек: (.+)\.$/, (match) => `These tracks are not on the disc: ${match[1]}.`],
    [/^Не нашёл DSF для дорожек (.+)\. В папке: (.+)\.$/, (match) => `No DSF for tracks ${match[1]}. In the folder: ${match[2]}.`],
    [/^Дорожка (\d+): ([\s\S]+)$/, (match) => `Track ${match[1]}: ${match[2]}`],
    [/^Не удалось запустить (.+): ([\s\S]+)$/, (match) => `Could not start ${match[1]}: ${match[2]}`],
    [/^Сбой преобразования: ([\s\S]+)$/, (match) => `Conversion failed: ${match[1]}`],
    [/^Пишу (FLAC|MP3|Opus|AAC)$/, (match) => `Writing ${match[1]}`],
    [/^Пишу фрагмент (FLAC|MP3|Opus|AAC)$/, (match) => `Writing a ${match[1]} preview`],
    [/^Обложка не найдена: ([\s\S]+)$/, (match) => `Cover not found: ${match[1]}`],
    [/^Ожидался (FLAC|MP3|Opus|AAC), получился другой кодек\.$/, (match) => `Expected ${match[1]}, got a different codec.`],
    [/^Не удалось прочитать DSF: ([\s\S]+)$/, (match) => `Could not read the DSF: ${match[1]}`],
    [/^Дорожка (\d+): нулевая длина\.$/, (match) => `Track ${match[1]}: the length is zero.`],
    [/^Будет преобразовано (\d+) дор\., около (.+)\. Подозрительных файлов: (\d+)\.$/, (match) => `Will convert ${match[1]} tracks, about ${match[2]}. Suspicious files: ${match[3]}.`],
    [/^sacd_extract завершился с кодом (\d+)\.$/, (match) => `sacd_extract exited with code ${match[1]}.`],
  ];

  function negotiate(saved, tags) {
    if (saved === "ru" || saved === "en") return saved;
    const list = tags && tags.length ? tags : [];
    for (const tag of list) {
      const base = String(tag || "").toLowerCase().replace("_", "-").split("-")[0];
      if (base === "ru" || base === "en") return base;
    }
    return "en";
  }

  function fill(template, vars) {
    let text = template;
    if (!vars) return text;
    for (const [name, value] of Object.entries(vars)) {
      text = text.replaceAll(`{${name}}`, String(value));
    }
    return text;
  }

  function mount(locale) {
    const lang = locale === "ru" ? "ru" : "en";

    function t(key, vars) {
      const template = TEXT[lang][key] ?? TEXT.en[key] ?? key;
      return fill(template, vars);
    }

    function serverText(text) {
      if (!text || lang === "ru") return text || "";
      if (SERVER[text]) return SERVER[text];
      for (const [pattern, render] of PATTERNS) {
        const match = pattern.exec(text);
        if (match) return render(match);
      }
      return text;
    }

    function formatHz(value) {
      const khz = value / 1000;
      const raw = Number.isInteger(khz) ? String(khz) : khz.toFixed(1);
      const shown = lang === "ru" ? raw.replace(".", ",") : raw;
      return `${shown} ${t("khz")}`;
    }

    function formatBytes(size) {
      const gb = size >= 1024 ** 3;
      const mb = size >= 1024 ** 2;
      const value = gb ? size / 1024 ** 3 : mb ? size / 1024 ** 2 : size / 1024;
      const digits = gb ? value.toFixed(1) : String(Math.round(value));
      const shown = lang === "ru" ? digits.replace(".", ",") : digits;
      return `${shown} ${t(gb ? "gb" : mb ? "mb" : "kb")}`;
    }

    function filesLabel(count) {
      if (lang !== "ru") return t(count === 1 ? "fileOne" : "fileMany", { count });
      const mod100 = Math.abs(count) % 100;
      const mod10 = mod100 % 10;
      if (mod100 > 10 && mod100 < 20) return t("fileMany", { count });
      if (mod10 === 1) return t("fileOne", { count });
      if (mod10 >= 2 && mod10 <= 4) return t("fileFew", { count });
      return t("fileMany", { count });
    }

    function areaLabel(area) {
      if (!area) return "";
      if (area.label === "Стерео") return t("stereo");
      if (area.label === "Многоканальный") return t("multichannel");
      const channels = /^(\d+) кан\.$/.exec(area.label || "");
      if (channels) return t("channelCount", { n: channels[1] });
      return area.label || "";
    }

    function status(code) {
      const keys = {
        pending: "statusPending",
        extracting: "statusExtracting",
        encoding: "statusEncoding",
        done: "statusDone",
        error: "statusError",
        skipped: "statusSkipped",
        running: "statusRunning",
      };
      return keys[code] ? t(keys[code]) : (code || "");
    }

    function joinAnd(items) {
      const word = t("andWord");
      if (items.length <= 1) return items[0] || "";
      if (items.length === 2) return `${items[0]} ${word} ${items[1]}`;
      return `${items.slice(0, -1).join(", ")} ${word} ${items[items.length - 1]}`;
    }

    return { locale: lang, t, serverText, formatHz, formatBytes, filesLabel, areaLabel, status, joinAnd };
  }

  function savedLocale() {
    try {
      const saved = JSON.parse(localStorage.getItem("kedr-settings") || "{}");
      return saved.locale;
    } catch (_error) {
      return null;
    }
  }

  const api = { TEXT, negotiate, mount, savedLocale };
  if (typeof window !== "undefined") window.KedrI18n = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;

  if (typeof document !== "undefined" && typeof navigator !== "undefined" && typeof localStorage !== "undefined") {
    const tags = navigator.languages && navigator.languages.length
      ? navigator.languages
      : [navigator.language];
    document.documentElement.lang = negotiate(savedLocale(), tags);
  }
})();
