# Usage

## Basic Usage

1. Launch the application (`python -m youmudow`, `python -m youmudow.main` or the `youmudow` entry point).
2. Paste a URL or search for content in the search bar.
3. Select a result: the detail panel shows its duration and an estimated size.
4. Pick a preset ("Music 320", "Video 1080", "Archive FLAC") or set format,
   quality, cookies, rate limiting, chapter splitting and subtitles by hand.
   Editing any field switches the preset back to "Custom".
5. Click **Download** (or add to queue) and watch progress in the queue panel.

`View > User Guide` (or `F1`) opens the same information inside the app as a
closable tab.

## Playlists and Channels

Paste a playlist URL, an `@handle`, or a `/channel/`, `/c/`, `/user/` URL (with
or without `/videos`, `/shorts` or `/streams`). The first page loads
immediately; **Load more** in the detail panel appends the next page without
duplicating entries. A page shorter than `playlist_limit` means the playlist is
exhausted, and the button disables itself.

## Queue, Retries and Tray

- Failed downloads retry with a growing wait (`max_retries`, default 2, range
  0-5). Cancelling during a retry stops immediately.
- The pending queue lives in `youmudow.db` (WAL) and is restored on the next
  start; a download interrupted by quitting is queued again.
- `View > Keep Running in Tray` makes the close button hide the window instead
  of quitting, so the queue keeps going. The tray menu offers Show, Start
  downloads, Pause or resume, open the downloads folder and Quit; Quit runs the
  same shutdown as `File > Exit`.

## Command-Line Interface

`youmudow-cli` is a headless front end over the same services as the window:
same queue, same SQLite library, same configuration.

```bash
youmudow-cli download "URL" --format mp3 --quality 320kbps --output ~/Downloads
youmudow-cli download "URL" --preset music-320 --subtitles es,en
youmudow-cli download --from-file canciones.txt --polite --json
youmudow-cli download "URL" --dry-run          # show the plan, no network
youmudow-cli download "URL" --list-formats     # every stream yt-dlp offers
youmudow-cli search "lofi beats" --limit 10 --json
```

Download options: `--format`, `--quality`, `--output DIR`, `--limit N`
(1-500, playlists and channels), `--preset music-320|video-1080|archive-flac`
(explicit `--format`/`--quality` win), `--subtitles [LANGS]`, `--embed-subs`,
`--split-chapters`, `--cookies FILE`, `--browser NAME`, `--rate-limit RATE`,
`--sleep SECONDS`, `--polite` (1M-rate limit plus a 2 s pause between requests),
`--proxy URL`, `--concurrent N`, `--retries N`, `--shutdown-when-done`,
`--skip-metadata`, `--from-file PATH`, `--json`, `--dry-run`, `--list-formats`.

Library and queue commands:

```bash
youmudow-cli history [--limit N] [--json] [--csv FILE] [--search TEXT] [--clear]
youmudow-cli history rm URL...              # drop the rows for those URLs
youmudow-cli queue [--json] [--clear] | queue add URL... | queue rm URL...
youmudow-cli queue export [--json] [--csv FILE] | queue run
youmudow-cli library check [--json]
youmudow-cli library scan FOLDER [--import] [--json]
youmudow-cli library stats [--json]
youmudow-cli library duplicates [--delete] [--json]
youmudow-cli library remove URL | library remove --missing
```

Other commands: `settings get KEY` / `settings set KEY VALUE` / `settings list`
(also `--set KEY=VALUE`/`--get KEY`/`--json`), `settings unset KEY`,
`settings reset`,
`doctor [--output FILE]`, `update`, `serve`, `completion bash|zsh|fish`,
`--version`.

Global flags: `--config FILE` (use another configuration file), `-v/--verbose`,
`-q/--quiet`, `--no-color`.

## Configuration

Settings are persisted automatically to a JSON file under the OS config
directory (e.g. `~/.config/youmudow/config.json` on Linux). This includes the
output folder, default format/quality, cookie options, window geometry,
`playlist_limit`, `max_retries`, `minimize_to_tray` and `notify_when_done`
(disable the desktop notification shown when the queue drains).

Besides `config.json` the app keeps `youmudow.db` (SQLite: history, pending
queue and subscriptions) and `youmudow.log`. `queue.json` and `history.json`
belong to older versions and are imported once into `youmudow.db`.

## Diagnostics

`Help > Export Diagnostics...` writes a single text file with the app version,
platform, Python, yt-dlp, ffmpeg, the YouTube environment probe, a redacted copy
of the config and the tail of the log. It runs off the UI thread, so the window
stays responsive.

## Output Formats

- Audio: MP3, M4A, OPUS, OGG, FLAC, WAV, AAC
- Video: MP4 (quality 360p/480p/720p/1080p/best)

## yt-dlp

YouMuDow requires the `yt-dlp` binary. Install it with `pip install yt-dlp` or
use **Help → Update yt-dlp** from within the app. ffmpeg must also be installed
for audio conversion and format merging.
