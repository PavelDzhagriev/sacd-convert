# Changelog

## 2.1.0

Kedr can keep the original DSD as DSF or DFF, hand a finished album to Plex or Roon, write the album folder in one step, and explain the window and the command line.

### DSD

- ISO, DSF, and DFF can be written back as DSF or DFF, without converting to PCM.
- Sample rate, bit depth, and lowpass do not apply to that path.

### Plex and Roon

- The window has a server folder, and a choice of None, Plex, or Roon.
- The server folder receives `Artist/Album`, with tracks named `01 - Title` and `cover.jpg`.
- Roon uses that watched folder. Kedr does not call Roon. On NAS or SMB the album appears after the next automatic rescan; Force Rescan is in Roon under Settings → Storage.
- Plex refresh runs after the album is already on disk. The request waits 5 seconds. A timeout, 401, 404, or a refused connection leaves the album in place.
- `--server-folder`, `--plex`, `--plex-library`, `--plex-token`, `--plex-section`, and `--plex-dry-run` do the same from the command line.
- Plex needs a PCM format. DSF and DFF are refused while Plex is selected.
- If Plex is selected with empty host or token, or Roon is selected with an empty server folder, the window warns and still lets the conversion start.

### Writing

- The album is written to a temporary folder on the same disk, then renamed to `Artist — Album`. A second album with the same name gets `(2)`, `(3)`, and so on.
- A failed server copy does not undo the local album.

### Help

- Fields in the window have a `?` note.
- `kedr help` and `kedr convert --help` describe the commands, folders, formats, and the server step.

## 2.0.0

The window queues albums, draws a spectrum for each finished track, and plays the result. A profile picks the format for a hi-fi player, a phone, or an archive.
