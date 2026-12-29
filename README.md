# Kedr — SACD ISO and DSF to FLAC, MP3, Opus, AAC, DSF, or DFF

Kedr converts a Super Audio CD image: SACD ISO (DSD ISO) and DSF to FLAC, MP3, Opus, AAC, or lossless DSF and DFF.

Website and downloads: [kedr-sacd.ru](https://kedr-sacd.ru/en/)

![Kedr, SACD ISO to FLAC](docs/window.png)

A Super Audio CD image stores one-bit DSD, often still packed as DST. FLAC and MP3 store PCM. DSF and DFF keep the original DSD. Kedr reads the table of contents, decodes DST, and writes the format you pick, with tags taken from the disc. The window is Electron. Conversion stays on the machine and is done by Python.

## Requirements

- macOS 11 or newer, or Windows 10/11. On Linux the Electron window and `python3 -m kedr` work as well.
- On a Mac, [Homebrew](https://brew.sh). On Windows, winget, which is already part of the system.
- Python 3.9+, Node.js, ffmpeg, and `sacd_extract`.

`sacd_extract` is a separate program from [sacd-ripper](https://github.com/sacd-ripper/sacd-ripper) (GPL-2.0). A SACD image needs that tool. ffmpeg does not open it. Kedr itself is MIT. The installer downloads the extractor and builds it separately.

## Install on a Mac

From the folder that contains this file:

```bash
./scripts/install-macos.sh
open ~/Applications/Kedr.app
```

The script installs `cmake`, `pkgconf`, `libxml2`, `ffmpeg`, Python, and Node, builds `sacd_extract`, installs Electron, and puts a Kedr shortcut in `~/Applications`. Homebrew keeps `libxml2` away from the system headers, and the script passes that path itself. The window opens a local page. The album stays on the machine.

Run the script again after you change this folder. It refreshes the shortcut.

## Install on Windows

In PowerShell, from the folder that contains this file. MSYS2 goes into `C:\msys64`, which usually needs an administrator:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install-windows.ps1
```

The script uses winget to install MSYS2, Python, Node, and ffmpeg, builds `sacd_extract.exe` with UCRT64 (its DLLs sit next to the executable), installs Electron, and puts a Kedr shortcut on the desktop. That shortcut is `dist\Kedr.cmd`. It starts Electron from this folder. There is no signed installer. Build it on Windows.

Keep the project folder where it is after installation. The shortcut points at it.

## Without the installer

From the same folder:

```bash
npm install
npm start
```

The same page in a browser, without Electron:

```bash
python3 -m kedr serve --open
```

## How to use it

1. Choose a file, or paste a path to an `.iso` or `.dsf`.
2. Read. The artist, album, and tracks appear. If the disc has stereo and 5.1, pick the area.
3. Choose where you will listen. Hi-Fi writes FLAC, a phone writes Opus or AAC, and the archive keeps a high-rate FLAC or the original DSD as DSF or DFF. The numbers below the profile can still be changed.
4. Choose a folder. Inside it, Kedr creates `Artist — Album`.
5. Convert. A finished track can be played from the bar at the bottom of the window, and its spectrum opens beside the track.

FLAC defaults: 176.4 kHz, 24-bit, 40 kHz lowpass, compression 8. The lowpass removes the ultrasonic noise of DSD. 352.8 kHz skips the extra downsampling, and the files are much larger.

MP3 defaults: LAME, 320 kbps, 44.1 kHz, 20 kHz lowpass. MPEG stores 44.1 or 48 kHz, and mono or stereo only. A multichannel area stays FLAC.

DSF and DFF keep the DSD bitstream. Sample rate, lowpass, and bit depth do not apply. Temporary extract files are deleted. If you stop a job, files already written stay.

## Multichannel (5.0, 5.1, 7.1)

Multichannel is written to FLAC only. Inside FLAC the channels are stored as PCM, and the layout is recorded in the `WAVEFORMATEXTENSIBLE_CHANNEL_MASK` tag: `5.1(side)` is `0x60F` and `5.1` (back) is `0x3F`. MediaInfo shows it as **Channel layout**.

- Sample rate for multichannel: 88.2, 176.4, or 352.8 kHz.
- Default layout is `5.1(side)`, mask `0x60F`. The window has a **Surround channels** switch, and the command line has `--surround side|back`. An explicit `--layout` overrides `--surround`.
- Switching side and back does not change the sound and does not move channels: only the layout label in the metadata changes.

**If the surround channels are silent or come from the wrong speakers, switch Side/Back first and repeat.** Only then check MediaInfo, then Audacity.

## Seamless (gapless) albums

For a live concert, an opera, or a continuous mix, turn on **Seamless album** in the window or pass `--gapless`. Kedr then converts the whole area as one continuous stream and cuts it into tracks afterwards, so the DSD decode and the resampler are never restarted at a track boundary and there is no click or ring.

- FLAC only. MP3, Opus, and AAC carry their own per-track padding, and DSF and DFF are copied as is.
- Track boundaries come from the disc `Track_Start_Time_Code`, not from the printed `Duration`: sacd_extract trims a few frames at track edges by default, so the trimmed length would put the cut in the wrong place.
- The extraction runs untrimmed (`sacd_extract -k -t ...`), which also removes sacd_extract's own boundary trimming.
- Tracks are processed one at a time, and the whole area is used: track selection and reordering do not apply.
- Your player must support gapless playback, or you will still hear a pause between files.

## Plex and Roon

After the album is on disk, Kedr can copy it for a home server.

![Plex fields in the Kedr window](docs/settings-plex.png)

**Server folder** copies the finished album as `Artist/Album`, with tracks named `01 - Title` and `cover.jpg` beside them. Roon only needs that watched folder. On a local disk Roon usually sees the album at once. On NAS or SMB it appears after the next automatic rescan, which can take hours. To rescan by hand in Roon: Settings → Storage → the three dots next to the folder → Force Rescan.

**Plex** can refresh a music section after the write. Fill in host, port, section key, and token. **Find sections** lists the keys. Plex needs a PCM format: FLAC, MP3, Opus, or AAC. If Plex does not answer, the album stays where it was written.

The token is stored in the window settings and sent only to the local Kedr core, then to your Plex server in the `X-Plex-Token` header.

```bash
python3 -m kedr convert "/path/Album.iso" -o ~/Music --server-folder ~/Music/Server
python3 -m kedr convert "/path/Album.iso" -o ~/Music --plex --plex-token TOKEN --plex-section 4
python3 -m kedr convert "/path/Album.iso" -o ~/Music --server-folder ~/Music/Server --plex --plex-token TOKEN --plex-section 4
python3 -m kedr convert "/path/Album.iso" -o ~/Music --plex --plex-library ~/Music/Plex --plex-token TOKEN --plex-section 4
python3 -m kedr convert "/path/Album.iso" -o ~/Music --plex-dry-run --plex-token TOKEN --plex-section 4
python3 -m kedr help server
```

`--plex-dry-run` prints the refresh URL, headers, and timeout, and does not send the request. `--server-folder` and `--plex-library` can point at different folders: the first is the server copy, the second is the Plex library copy.

## Command line

```bash
python3 -m kedr serve --open
python3 -m kedr info "/path/Album.iso"
python3 -m kedr convert "/path/Album.iso" -o ~/Music --mode stereo --rate 176400
python3 -m kedr convert "/path/Album.iso" -o ~/Music --format mp3 --bitrate 320
python3 -m kedr convert "/path/Album.iso" -o ~/Music --format dsf
python3 -m kedr convert "/path/Album.iso" -o ~/Music --format dff
python3 -m kedr convert "/path/Album.iso" -o ~/Music --mode multi --tracks 1,2,4
python3 -m kedr convert "/path/Album.iso" -o ~/Music --server-folder ~/Music/Server --dry-run
python3 -m kedr help
python3 -m kedr tools
```

`--mode multi` selects the multichannel area, when the disc has one. MP3 refuses that area, because MP3 holds mono and stereo only. `--dry-run` prints the album path and the file list and writes nothing.

`npm start` opens the desktop window. `python3 -m kedr` with no command opens the same page in a browser.

## Tests

```bash
python3 -m unittest discover -s tests
```

The tests convert a synthetic 440 Hz tone to FLAC, MP3, DSF, and DFF. A full SACD ISO is not in the repository. Those files are someone else's recordings.

## Privacy

The audio stays on the machine. Kedr asks MusicBrainz only when that option is turned on. The request sends the album and artist names, so an empty year, genre, or label can be filled in. The answer is cached. Files are not uploaded. A Plex refresh goes only to the host you enter, and only after the album is written.

## Covers

A JPEG or PNG you choose is embedded in FLAC, MP3, AAC, and DSF. DFF stores title and artist, and the cover goes into an ID3 chunk. Without a chosen file, Kedr looks for `cover.jpg` next to the disc, and, when MusicBrainz is on, for art from the Cover Art Archive. Opus in the current ffmpeg does not accept an embedded picture. The audio is still written in full.

A 30-second preview is a separate file, `01 Title.preview.flac`. It carries the same tags and cover, and its comment starts with `Kedr preview`.

## Limits

- FLAC, MP3, Opus, and AAC are PCM. DSF and DFF keep the original DSD.
- Kedr reads a complete Super Audio CD image.
- MP3 is mono or stereo, at 44.1 or 48 kHz. 5.1 stays FLAC.
- Many players play only stereo FLAC.
- The macOS download is a disk image for Apple Silicon. The Windows download is an installer for 64-bit Windows 10 and 11. Neither file is notarized or signed. From a checkout, `scripts/install-macos.sh` and `scripts/install-windows.ps1` still build a local shortcut.
