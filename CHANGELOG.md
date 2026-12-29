# Changelog

All notable changes to this project will be documented in this file.

## [1.32.0] - 2026-12-14

### Added

- `settings get KEY`, `settings set KEY VALUE`, `settings list`,
  `settings unset KEY` and `settings reset` in the CLI, alongside the existing
  `--get/--set/--json` forms
- `queue rm URL` removes entries from the saved queue, and
  `queue export [--json|--csv PATH]` prints or writes it
- `history rm URL...` deletes finished downloads by URL
- `download --list-formats URL` shows the formats yt-dlp offers for a video
- Pasting or dropping several links at once queues them as a batch instead of
  searching the first one
- A desktop notification reports how many downloads finished and how many
  failed when the queue drains (`notify_when_done` turns it off)
- The queue context menu can copy the source URL or the equivalent yt-dlp
  command, and the tray menu gained "Pause or resume" and
  "Open downloads folder"
- `.pre-commit-config.yaml` runs ruff and mypy on every commit, and
  `make coverage-html` / `make clean` wrap the common chores
- The README documents the pipx, uv and pip install routes next to the
  prebuilt executable and the source checkout
- Keyboard accessibility coverage: every documented shortcut is checked, plus
  the focus order of the search box and the focus grab of dialogs
- A scheduled end-to-end workflow (`e2e.yml`) that runs the opt-in real-yt-dlp
  tests weekly and on demand
- A `make ci` target that mirrors the lint, format, type and test gates

### Changed

- `ui/window.py` is split into `window_layout.py` (widget construction) and
  `window_commands.py` (menu, library and maintenance commands); behaviour and
  the public surface of `MainWindow` are unchanged
- Test coverage is enforced on statements and documented exclusions, and now
  sits at 98 % with only justified `pragma: no cover` markers
- `cli.py` is just the argument dispatch; the commands live in
  `cli_commands.py`
- `LICENSE` metadata uses the SPDX string form, which removes the setuptools
  deprecation warning

### Fixed

- The HTTP API starts new downloads from the saved settings (format, quality,
  subtitles, chapters...) and only overrides what the request specifies;
  batches validate format/quality and clone the options per video, and
  changing `output_path` also moves the running download service
- Downloads keep the video id in their filename (`Title [id].ext`), so two
  different videos with the same title no longer overwrite each other
- `queue add` no longer crashes when the saved queue contains a corrupt entry;
  the unreadable entries are dropped instead of aborting the rewrite
- The integration `pump()` helper lives in its own module so the unit and
  integration conftests can no longer shadow each other under `--cov`
- A download whose file was deleted between `stat()` and the sort no longer
  aborts the library scan
- Polling tests use events instead of sleeps where a sleep was masking races,
  and the suite passes on Windows and with the minimum Pillow again

## [1.31.7] - 2026-12-13

### Added

- A single-instance lock (`youmudow.lock`) so two windows cannot share the same
  profile, queue and SQLite database
- SSE clients can reconnect with `Last-Event-ID`; the server replays the last
  256 events, so a dropped connection does not lose a terminal event
- `requirements.lock` with hashes, plus a CI job that installs it with
  `--require-hashes`
- Opt-in end-to-end tests against the real yt-dlp (`YOUMUDOW_E2E=1`), including
  a local HTTP download
- The UI integration suite now also runs on the Windows CI runner

### Security

- The log file and the SQLite database are forced to `0600`
- `busy_timeout=5000` is set explicitly on the SQLite connection

### Fixed

- A corrupt database is moved aside and recreated instead of preventing the app
  from starting; history committed before a crash survives the reopen
- PyInstaller builds export `SOURCE_DATE_EPOCH` and `PYTHONHASHSEED=0` for a
  more reproducible archive

### Changed

- Minimum branch coverage raised from 87 % to 88 %
- `license = "MIT"` in SPDX form with `setuptools>=77`

## [1.31.6] - 2026-12-13

### Security

- `PATCH /api/settings` only accepts absolute output/cookie paths
- Deleting duplicates refuses any file outside the output folder
- The update dialog only opens a github.com release page, never an arbitrary
  URL from the API response
- `make_server` now requires a token even on loopback

### Fixed

- Queue IDs survive a restart instead of restarting at zero
- The server's ID counter resumes above the highest restored ID
- SQLite sets an explicit 5 s busy timeout for GUI + server contention
- Server shutdown closes SSE streams and joins handler threads
- Titles that contain " | " are no longer mangled in flat results

### Changed

- Diagnostics moved to the app layer and the JS runtime helper to adapters;
  a new architecture test enforces the dependency direction
- Remaining history/About strings are translated
- The executable ships with an icon; PyInstaller 6.22.3
- Releases publish build provenance attestations

## [1.31.5] - 2026-12-13

### Fixed

- Closing the app no longer freezes the interface: the shutdown runs on its
  own thread, keeps Tk processing events, shows "Closing application..." and
  destroys the window only when the services have finished
- A settings save that fails during shutdown is logged instead of aborting the
  close
- Tk is never touched from worker threads: notifications go through a
  thread-safe queue drained on the main thread, with strict FIFO order and no
  callbacks after the window is destroyed
- Download subprocesses are registered and terminated on stop: stopping the
  queue kills its own yt-dlp/ffmpeg children without touching an in-flight
  search or update check
- `stop()` waits once for all workers instead of once per worker, and escalates
  to terminating the survivors' processes
- Enqueuing a batch is linear instead of O(n^2); adding the same URL from two
  threads now queues it once
- Stopping downloads resyncs the UI with the videos the service requeued
- A terminal SSE event is delivered even when the subscriber queue is full,
  so a completed download is no longer lost
- The JSON history deduplicates against the whole list and no longer loses a
  snapshot when two threads notify at once

### Security

- URLs loaded from the persisted queue must be http(s); argument-like values
  are dropped before they can reach yt-dlp's argv, and the adapter refuses any
  unsupported URL it is asked to download
- The HTTP API applies a 30 s socket timeout and caps concurrent connections
  at 64, closing excess sockets instead of letting them hang

### Changed

- Release builds and documentation cover Linux and Windows only (macOS was
  already untested and is no longer promised)
- CI actions moved to Node 24-ready majors (`checkout@v5`, `setup-python@v6`,
  `upload-artifact@v6`, `download-artifact@v7`, `action-gh-release@v3`)
- The docs describe SQLite as the active store; `queue.json` and
  `history.json` are documented as legacy files imported once

## [1.31.4] - 2026-12-09

### Fixed

- Closing the app (or the CLI exiting, even on an error) now takes down any
  `pip` or `yt-dlp` helper process still running, instead of leaving it
  orphaned in the background
- Cancelling a playlist fetch kills the `yt-dlp` process and drops a page
  that arrives after the cancel, instead of letting both carry on
- Queue persistence is serialized, so a slow flush can no longer overwrite
  the file with an older snapshot
- The "downloading" flag is derived from the controller state, so it can no
  longer be left stuck after an error

### Changed

- CLI: `--retries` rejects values outside 0-5 instead of silently clamping
  them, `--help` documents the generated server token, `queue run`, the
  shared output flags, and shows usage examples

## [1.31.3] - 2026-12-02

### Security

- The headless server now requires a token even on localhost (generated and
  printed when none is given), redacts sensitive keys from `GET /api/settings`,
  caps the request body at 1 MiB and compares tokens in constant time

### Fixed

- Reordering the queue now refreshes the panel immediately
- A download's "Downloaded / Error" status no longer gets overwritten by
  "Ready" a moment later
- Finishing a download that was already removed (cancel/stop race) no longer
  records a duplicate row
- Stopping all downloads keeps the cancelled entries visible instead of
  dropping them
- Titles containing a " | " separator are no longer corrupted in flat results
- The JSON history deduplicates against the whole list, not just the last 50
- Localhost and intranet URLs are accepted again

### Changed

- `Pillow>=10,<14` (up from `<13`), which closes 42 CVEs present in Pillow 12.x
- Dev dependencies: `pytest` 9.0.3

## [1.31.2] - 2026-12-01

### Fixed

- The headless server assigns unique queue ids and persists/restores the queue
  in the same SQLite library as the window
- A download that finishes as the app closes is recorded instead of lost, and
  a failed download is no longer re-queued forever
- Retries no longer multiply: the adapter's own loop is disabled when the
  service controls retries
- `cancel_video` reports failure for unknown videos, a failed dispatch keeps
  the queue order, and concurrency changes apply live
- Downloads record their real file size (library size and duplicate detection
  now see them); history dedup covers the whole table; the app closes its
  SQLite store on shutdown

## [1.31.1] - 2026-12-01

### Changed

- `youmudow-cli`'s argument parser lives in `cli_parser.py`; `cli.py` keeps the
  command handlers and drops from 1164 to 853 lines
- The window's search and playlist paging moved to `ui/window_search.py`, which
  also owns the paging state, and the state observer moved to
  `ui/window_state.py`; `window.py` drops from 1117 to 950 lines
- No behaviour change: every command, shortcut and screen works as before

## [1.31.0] - 2026-12-01

### Added

- The headless server exposes the library and the settings:
  `GET /api/library/stats`, `POST /api/library/duplicates` (with
  `{"delete": true}` to remove the extra copies), `GET /api/settings` and
  `PATCH /api/settings`
- Failure notifications offer a **Retry** button on Linux (`notify-send
  --action`), which re-queues every failed download
- `docs/README.es.md` and `docs/usage.md` document the whole CLI surface added
  since 1.21

## [1.30.0] - 2026-12-01

### Added

- CLI: `download --preset music-320|video-1080|archive-flac`; explicit
  `--format`/`--quality` still win over the preset
- CLI: `--subtitles [LANGS]` and `--embed-subs` for subtitle downloads
- CLI: `--concurrent N` to run several downloads at once
- CLI: `--shutdown-when-done` powers the machine off after a run with no
  failures (it stays up and says so when something failed)
- CLI: `library stats [--json]` with totals by month, format and channel
- CLI: `library duplicates [--delete] [--json]` finds files that share size and
  duration and can delete the extra copies
- CLI: `history --search TEXT` filters by title, channel or path
- CLI: `doctor --output FILE` writes the diagnostics report next to the console
  summary
- CLI: `download --dry-run` describes what would be fetched without any network
  access
- CLI: global `--config FILE`, `--verbose`, `--quiet` and `--no-color`
- CLI: `completion bash|zsh|fish` prints a shell completion script
- CLI: `queue run` downloads the saved queue and empties it
- CLI: `library remove URL` and `library remove --missing` forget history rows
- CLI: `history --clear` empties the history
- CLI: `update` checks whether a newer YouMuDow release exists
- CLI: `download --proxy URL` and `--retries N`

## [1.29.0] - 2026-12-01

### Added

- CLI: `history --csv PATH` exports the library as CSV
- CLI: `library check` lists recorded downloads whose file is gone, and
  `library scan FOLDER [--import]` finds media files that are not in the library
- CLI: `queue add URL...` queues URLs from a script, skipping duplicates and
  rejecting unsupported links
- CLI: `settings --set KEY=VALUE`, `--get KEY` and `--json` read and change the
  same configuration the window uses
- View > Larger Text cycles normal/large/huge text on restart
- View > High Contrast switches to a maximum-contrast palette immediately

### Changed

- Search results build cards on demand: a 500-entry search now paints the first
  screen in ~100 ms instead of creating all 500 widgets (~700 ms), and the rest
  appears as you scroll
- The menubar, language switch and update check moved out of `window.py`

### Fixed

- Frozen builds now bundle `pystray` and `tkinterdnd2`, so the tray icon and
  drag-and-drop work in the released binaries

## [1.28.0] - 2026-11-25

### Added

- `Alt+1`, `Alt+2` and `Alt+3` switch between the Search, History and Library tabs
- A visible focus ring around the results while they hold keyboard focus
- A Spanish quick-start guide at `docs/README.es.md`
- Unit tests now also run on macOS and Windows in CI

### Changed

- Secondary text now meets WCAG AA contrast on both themes (the dark palette
  was at 2.7:1)
- State snapshots are coalesced into one repaint per frame instead of one per
  download event

## [1.27.0] - 2026-11-25

### Added

- Search inside the library by title, channel or file path from the Library tab
- `Queue > Shut down when finished`: powers the machine off when the queue
  drains, with a 60-second countdown cancelled by Escape. It refuses to shut
  down when anything failed during the session
- `Find duplicates` in the Library: groups files sharing size and duration,
  keeps the newest copy and asks before deleting the rest
- Portable mode: `YMD_PORTABLE=1` or a `youmudow.portable` file beside the
  executable keeps config, database, cache and logs in a `data` folder there

## [1.26.0] - 2026-11-24

### Changed

- The repetitive "run this in a thread, deliver the result on the Tk loop"
  pattern now lives in `ui/background.py`. Diagnostics export, the update check
  and playlist paging all go through it, so a worker can no longer touch Tk by
  accident and a failure has one place to be handled.

## [1.25.0] - 2026-11-24

### Changed

- Settings now go through a typed schema: every key has a declared default and
  a coercer, so a hand-edited `config.json` with `"max_retries": "3"` or
  `"subtitles": "yes"` loads as `3` and `True` instead of breaking at use time.
  Unknown keys are preserved.

## [1.24.2] - 2026-11-24

### Changed

- `MainWindow` no longer carries library, import, tray and shutdown logic:
  those live in `ui/window_actions.py` and `ui/window_lifecycle.py`, with the
  window keeping one-line delegates so callers and tests are unchanged. No
  behavior change.

## [1.24.1] - 2026-11-24

### Changed

- Failure classification now lives in the domain (`domain/errors.py`); the UI
  only renders the summary, so the same rules serve the queue, the CLI and any
  future consumer.

## [1.24.0] - 2026-11-24

### Changed

- The GUI, the CLI and the headless server now build their services through a
  single composition root (`bootstrap.build_services`), so the wiring lives in
  one place instead of three.

## [1.23.0] - 2026-11-24

### Added

- The SQLite library now carries a schema version (`PRAGMA user_version`) and
  runs numbered migrations inside a transaction, so a failed upgrade rolls back
  instead of leaving a half-changed database
- `PRAGMA quick_check` on startup: a corrupt database is reported and the app
  falls back to the JSON history instead of crashing

## [1.22.1] - 2026-11-23

### Fixed

- Downloads made with `youmudow-cli` are now recorded in the shared library, so
  a later `--from-file` run skips what was already downloaded instead of
  fetching it again. Applies to single URLs, batches and playlists.

## [1.22.0] - 2026-11-23

### Added

- `youmudow-cli download --cookies`, `--browser`, `--rate-limit`, `--sleep`
  and `--polite`, so batches can slow down or authenticate without editing the
  app configuration
- Batch JSON output adds a `hint` when YouTube rejects a request with the bot
  check, pointing at the cookie options

## [1.21.0] - 2026-11-23

### Added

- CLI: `search --json`, plus `history` (text or `--json`) and `queue`
  (`--json`, `--clear`) reading the same SQLite library as the app
- Headless server: `GET /api/events` streams download events as
  server-sent events, so a client can follow progress without polling
- Performance guards in CI: repainting a 500-row queue and the first result
  batch are now measured on every run

## [1.20.0] - 2026-11-23

### Added

- `youmudow-cli doctor` checks Python, yt-dlp, ffmpeg, the output and config
  folders and the library database, and prints a pass/fail report
- The CI build starts the packaged binary under a virtual display for 25
  seconds, so a broken PyInstaller bundle fails before a release

### Changed

- `youmudow.log` rotates at 5 MB with three backups instead of growing forever

## [1.19.0] - 2026-11-23

### Changed

- The History and Library tabs are built the first time you open them instead
  of at startup. Measured on the dev machine: the two panels cost ~25 ms of the
  ~300 ms window build, and many sessions never open either tab.

## [1.18.0] - 2026-11-23

### Changed

- The queue panel only touches the rows that changed instead of reordering the
  whole tree on every progress event: 3.4 ms → 0.4 ms per repaint with 500
  queued entries

## [1.17.0] - 2026-11-21

### Added

- **Add New**: queue only the playlist entries that are not in the library yet,
  with a status line saying how many were queued and skipped
- Library folder scan: finds media files the library does not know about and
  imports them into the history
- Disk-space guard: `Download` refuses to start when the estimated size plus a
  64 MB margin does not fit on the output volume

## [1.16.0] - 2026-11-21

### Changed

- The first window now explains itself: the results pane shows what to do
  (paste a link, search by name, drag a link) with a "Paste from clipboard"
  button, instead of an empty rectangle
- The queue panel stays hidden until there is work, the detail panel says "No
  video selected" instead of showing a dash and an empty thumbnail, and
  Download / Add All / Export list / Load more / Pause start disabled

## [1.15.1] - 2026-11-21

### Changed

- Search results render in batches: the first screenful appears at once and
  the rest fills in without freezing the window. A 500-entry channel now opens
  in under a second of main-thread work instead of several seconds; the first
  batch costs ~100 ms, down from ~410 ms for 50 results.

## [1.15.0] - 2026-11-21

### Added

- The queue panel summarizes failures by cause (private, cookies, geo,
  network, disk, unsupported, other) and offers **Retry failed** to re-queue
  every failed entry at once

## [1.14.0] - 2026-11-21

### Added

- `youmudow-cli download --from-file urls.txt --json` downloads a whole list,
  skips URLs already in the history and prints a JSON summary an agent or a
  script can read
- `POST /api/downloads/batch` for the same operation over the headless server

## [1.13.0] - 2026-11-21

### Added

- Headless server: `youmudow-cli serve` exposes a small JSON API over the
  shared queue (enqueue, list, pause/resume, delete, health), bound to
  localhost unless `--token` protects a wider bind
- Sort search results by relevance, shortest or longest
- Export the loaded playlist as an `.m3u` file
- Several subtitle languages at once (`es,en`), with the value normalised
  before reaching yt-dlp

## [1.12.0] - 2026-11-21

### Added

- **Library tab** over the SQLite database: totals, breakdown by format,
  channel and month, plus "Open folder".
- **Library check**: lists history entries whose file is gone and
  "Re-download missing" queues them again in one click.
- **Import URLs...** (File menu): load a `.txt` or `.csv` list, one link per
  line, ignoring blanks and `#` comments.
- **Queue controls**: pause/resume dispatching, drag a row to reorder the
  pending queue, and "Move to top" in the right-click menu.

## [1.11.0] - 2026-11-21

### Added

- SQLite library (`youmudow.db`): download history, the pending queue and
  subscriptions now live in a real database instead of being rewritten as JSON
  on every change
- Existing `history.json` and `queue.json` are imported automatically on the
  first start; the JSON files are left untouched as a backup
- If the database cannot be opened, the app keeps working with the JSON files
  and logs why

## [1.10.0] - 2026-11-19

### Added

- Spanish interface: menus, buttons, status messages and the in-app guide.
  `View > Language` offers English, Español and Automatic (the default, which
  follows the system locale); changing it asks for a restart
- Startup check for a newer release on GitHub, with `Help > Download Update...`
  opening the release page. It never downloads or replaces anything by itself,
  and `"check_for_updates": false` turns it off

## [1.9.0] - 2026-11-19

### Added

- Drag a link from the browser onto the window to search it (needs
  `tkinterdnd2`; without it the app runs unchanged)
- `Delete` removes the selected row from the queue panel
- `Ctrl+Shift+S` starts the queue from anywhere in the window

## [1.8.0] - 2026-11-18

### Added

- In-app user guide: `View > User Guide` (or `F1`) opens a scrollable, closable
  Guide tab covering search, playlists and paging, formats and presets, the
  preview, queue/retries/restore, subtitles and chapters, cookies, the tray,
  diagnostics and the CLI.

## [1.7.0] - 2026-11-18

### Added

- Playlist pagination: a playlist or channel loads its first page and a
  **Load more** button in the detail panel fetches the next one, appending
  without re-fetching what is already on screen. A new search resets the paging
  state, and no request is made once the playlist is exhausted.

### Changed

- `playlist_limit` now means "entries per page" (1-500) instead of a hard cap
  on the total number of entries loaded.

## [1.6.1] - 2026-11-18

### Fixed

- Cancelling a download while an attempt is failing now reports it as
  cancelled instead of failed
- A retry is visible in the log panel, and the queue row keeps its progress
  instead of showing the stale failure
- yt-dlp's own retries are disabled while the app retries the download, so the
  attempts are not multiplied
- `queue.json` is written by a background thread that coalesces bursts, instead
  of a file write on the UI thread for every enqueue
- `queue.json` no longer stores cookie file paths or browser profiles
- Export Diagnostics reads the live configuration instead of re-reading the
  config file, and reads only the tail of the log
- Enabling "Keep Running in Tray" shows the icon immediately instead of waiting
  for the next close
- `reset()` keeps the queue file and the retry setting
- The restored queue count is logged once, not twice

## [1.6.0] - 2026-11-18

### Added

- Channels: `@handle`, `/channel/`, `/c/` and `/user/` URLs queue their videos,
  with or without the `/videos`, `/shorts` or `/streams` suffix
- `playlist_limit` setting (1-500, default 50) and
  `youmudow-cli download <url> --limit N` for playlists
- Duration and estimated size in the detail panel, computed from the real
  format list reported by yt-dlp
- Download presets: "Music 320", "Video 1080" and "Archive FLAC"; editing any
  field switches back to "Custom"
- Failed downloads retry with backoff (`max_retries`, default 2)
- The pending queue is saved to `queue.json` and restored on startup, with a
  "Restored N download(s)" status message; a download interrupted by quitting
  is queued again for the next run
- Optional system tray (`minimize_to_tray`): closing the window keeps the queue
  running, with Show / Start downloads / Quit
- `Help > Export Diagnostics...` writes version, platform, yt-dlp, ffmpeg,
  environment status, a redacted config and the log tail into one file

### Changed

- Search results highlight the first entry and preview its details immediately

## [1.5.1] - 2026-11-14

### Added

- The thumbnail cache now has a 32 MiB budget on disk (`DEFAULT_MAX_BYTES`) and
  evicts the least recently used thumbnails until the cache fits, either when
  writing or when the app starts and finds a cache left large by a previous run

## [1.5.0] - 2026-11-14

### Added

- `File > Clear Thumbnail Cache` empties the memory and disk caches and
  confirms it in the status bar
- A failed thumbnail is retried once after 1.5 s; the retry is dropped if the
  card has moved on to another URL
- `youmudow.ui.typed.readonly_property()` declares the read-only window
  interfaces once instead of eight hand-written properties

### Changed

- The search placeholder is an overlaid label instead of text written into
  `search_var`, so the variable only ever holds what the user typed
- `configure_widget()` accepts a mapping and non-string values, removing the
  per-call workarounds around Tkinter options
- Cards show "Untitled video" and "Metadata unavailable" instead of blank
  fields when a search result lacks metadata
- Test coverage is 87.31 %, up from 86.6 %

## [1.4.0] - 2026-11-14

### Added

- The UI layer is now type-checked by mypy with no per-package override:
  `youmudow.ui.typed` provides the typed Tkinter helpers (`FontSpec`,
  `configure_widget`, `setattr_any`) and `youmudow.ui.protocols` defines the
  `MainWindowProtocol` interface the widgets are typed against
- `SearchEntry` has a history dropdown (`set_history`, `open_history`,
  `close_history`, `history_is_open`) with a lazily created list, opened with
  the Down arrow and navigated with Up/Down; Escape closes it without
  cancelling the search
- `SearchEntry` shows a clear button while it holds text
- `AppController.set_max_concurrent()` is public, so the options panel no
  longer reaches into the download service to honour the concurrency setting
- The test suite fails fast when a test leaks a Tk root or a thumbnail worker,
  instead of aborting the interpreter later

### Changed

- The search bar uses the `SearchEntry` and `RoundedButton` components instead
  of a `ttk.Combobox` with a hand-rolled placeholder and three `tk.Button`s;
  every keyboard shortcut is preserved
- `RoundedButton` repaints when the theme changes, because it resolves its
  colours at draw time
- `SearchEntry` encapsulates its inner entry behind `bind_shortcut()` and
  `select_all()`, so callers no longer touch private Tk widgets
- `write_atomic()` fsyncs the parent directory after the rename, so a saved
  file survives a power loss

### Fixed

- The intermittent `Fatal Python error: Aborted` in the test suite. Three
  separate leaks fed the garbage collector objects it then freed off the main
  thread: a `Mock` called from the version-check daemon, a `tk.Tk()` left alive
  by a fixture, and `ttk.Style()` creating an implicit root. `StyleManager` now
  takes a master, the fixtures destroy their roots, and `tests/conftest.py`
  collects on the main thread and fails the test that leaks
- `DetailPanel` requires an injected `ThumbnailLoader` instead of silently
  spawning a real one, so tests no longer start a background thread or write to
  the user's cache
- The test jobs no longer run mypy in a subprocess, which used to turn a single
  type error into three failing jobs
- Pillow is pinned to `>=10,<13` and CI runs the minimum supported version, so
  the drift between local and CI toolchains is caught in a pull request

## [1.3.0] - 2026-11-12

### Added

- Development scripts for the UI modernization: `scripts/smoke_boot.py`
  (headless boot check against the real X display) and
  `scripts/measure_startup.py` (wall-clock startup measurement), the baseline
  harness for the modernization work
- A modern UI component library under `ui/widgets/components/`: rounded
  buttons, cards, a search entry with placeholder and focus ring, a loading
  spinner and empty-state views
- Scrollable thumbnail cards replace the search-results table, with lazy
  thumbnail loading, keyboard navigation (arrows/Enter) and multi-select
- A thumbnail cache (`~/.cache/youmudow`, LRU of 200 entries) and an
  asynchronous thumbnail loader that never blocks the UI thread

### Changed

- The three theming paths (ttk styles, widget walk, results-table styling) are
  unified into a single `apply_theme(root, colors)` call
- A larger, more legible type scale with explicit tokens (`display`/`h1`/`h2`/
  `h3`/`body`/`small`/`label`/`mono`)
- Atomic config/history persistence is shared in `services/persistence.py`
  (removes two duplicated copies of `write_atomic`/`backup_corrupt`)
- Thumbnail resolution in the controller is a single `_apply_thumbnail`
  helper (was three duplicated loops)
- The options form is built from reusable row builders instead of
  hand-written rows, and window shortcuts move to `_bind_shortcuts()`

- Repository cleanup: `ai.txt`, `robots.txt` and the local packaging leftovers
  are gone from the working tree, so a checkout contains only what the
  application and its docs use
- The yt-dlp adapter is split into `ytdlp_args.py` (CLI arguments),
  `ytdlp_parsing.py` (progress, JSON, playlist, duration and error parsing),
  `ytdlp_process.py` (subprocess execution, timeouts, process-group signals)
  and `ytdlp_files.py` (output resolution); `ytdlp_adapter.py` keeps the
  orchestration
- The download service is split into `download_events.py`, `download_queue.py`
  and `download_worker.py`; `download_service.py` keeps the pool and callback
  orchestration
- `DetailPanel` composes `options_panel.py` and `queue_panel.py`, and
  `MainWindow` delegates menus, startup checks and actions to `menubar.py`,
  `startup_checks.py` and `actions.py`
- Every moved symbol keeps its original import path: the public API of
  `YtdlpAdapter`, `DownloadService`, `DetailPanel` and `MainWindow` is
  unchanged and existing imports keep working
- Theme repainting no longer recurses through the widget tree; it is driven by
  the rule table in `ui/styles/theme_apply.py`, which is unit-tested with a bare
  Tk root instead of a full window
- `DownloadQueue` is now the single owner of queued videos. `StateManager`
  holds a `DownloadQueue` instead of its own list, and the identity-or-URL
  matcher exists once instead of four times, so the state and the download
  service can no longer disagree about which duplicate a removal targets
- `app/state.py` no longer keeps a parallel duplicate-URL guard that had to
  be kept in sync with `DownloadService._is_known`

### Removed

- `ai.txt` and `robots.txt`: a desktop application publishes no HTTP content,
  so neither file ever had any effect
- `build/`, `dist/`, `src/youmudow.egg-info/` and `UNKNOWN.egg-info/` — local
  packaging artifacts, already covered by `.gitignore`

### Added

- `python -m youmudow` launches the application, the same as the `youmudow`
  entry point
- `py.typed` (PEP 561) is declared as package data, so type checkers read the
  inline annotations of `youmudow` instead of treating it as untyped
- `services/environment_service.py` detects the available JS runtime (deno,
  node, QuickJS) and the presence of the `yt-dlp-ejs` challenge-solver scripts,
  and can clear yt-dlp's player cache and refresh `yt-dlp[default]`
- The yt-dlp adapter now automatically passes `--js-runtimes node|quickjs` when
  a non-default runtime is detected — fixes YouTube `HTTP Error 403: Forbidden`
  caused by unsigned/stale download URLs (EJS is required since Oct 2025)
- On startup YouMuDow checks the YouTube environment and, if a JS runtime is
  present but the EJS scripts are missing, installs them automatically in the
  background; a stale player cache is also cleared
- New Help menu command "Repair YouTube Downloads" clears the yt-dlp cache and
  installs the latest `yt-dlp[default]` (EJS scripts included)

### Fixed

- `window.py` imported `copy` as a function (`from copy import copy`); calls
  to `copy.copy()` failed with `AttributeError: 'function' object has no
  attribute 'copy'` when starting a download
- The queue panel is keyed on a stable per-entry id instead of the video URL,
  so re-downloading a finished video no longer raises
  `TclError: item ... already exists` and freezes the panel for the rest of
  the session
- Failed and cancelled downloads no longer render as `Completed | 100%`:
  `StateManager.finish_download()` only records `DONE` as completed and keeps
  every other outcome in a separate list, and the panel derives its label and
  progress from `Video.status`
- Right-click > "Remove from queue" now works on finished rows too, and
  targets the exact entry when a URL appears both as finished and re-queued
- The finished download lists keep only the most recent 50 entries, so they
  stop growing the cost of every state snapshot for the whole session
- `MainWindow._update_from_snapshot()` logs exceptions instead of letting
  Tkinter silently discard them
- Finishing one download no longer re-enables the Search button while other
  downloads are still running; the busy flags are derived only from the state
  snapshot
- `File > Exit` ran `root.quit()` instead of the close handler, so it skipped
  saving the configuration, stopping in-flight downloads and flushing the
  history; every setting was silently lost on exit
- `EventBus` log handlers now go through `MainWindow._schedule()` like every
  other cross-thread callback; previously `LogTerminal.after_idle()` was called
  from yt-dlp's output reader thread, and a single failure left the log panel
  permanently blank
- `LogTerminal.append()` restores its flush flag when scheduling the render
  fails, so the terminal recovers instead of swallowing every later line
- The detected QuickJS runtime is passed to yt-dlp as `quickjs`; the `qjs`
  binary name was being used as the runtime key, which yt-dlp does not
  recognise, so the flag silently disabled the JS runtime on every yt-dlp call
- `config.json` and `history.json` are now written atomically (temp file in the
  same directory + `fsync` + `os.replace`), so a crash or a full disk during a
  save can no longer leave truncated JSON behind
- A corrupt `config.json` or `history.json` is renamed to `<file>.corrupt`
  before the defaults/empty history are used, instead of being silently
  discarded; the old behaviour wiped every setting and all 500 history entries
- `AppConfig` no longer crashes at startup when the config file holds a JSON
  root that is not an object (`[]`, `"x"`, `5`) or contains non-UTF-8 bytes —
  both raised `TypeError`/`UnicodeDecodeError` past the loader and the window
  never opened
- "Update yt-dlp" now also tries `pip install --upgrade yt-dlp` when the
  `yt-dlp` binary is missing from `PATH` (the case the fallback actually
  repairs); an error is only reported when both attempts fail, and the message
  names both
- The startup yt-dlp version check, `Help > yt-dlp version` and `Help > About`
  no longer run `yt-dlp --version` on the Tk main thread; a slow or hanging
  `yt-dlp` froze the whole window (including the progress `after` loop) for up
  to 10 s, 3 s after launch and on every About click. The version is now
  resolved on a daemon thread and every UI update goes through
  `MainWindow._schedule()`
- A bad value in the Concurrent field no longer aborts the whole configuration
  save on exit: each field is now written under its own guard and `save()` is
  always attempted, instead of one bad `IntVar` silently discarding format,
  quality, subtitles, cookies, rate limit, theme and geometry
- yt-dlp's player cache is no longer wiped on every launch. It is cleared only
  when a real problem is detected (a JS runtime present without the EJS
  scripts) or by the explicit `Help > Repair YouTube Downloads`; a healthy
  environment no longer pays for a full yt-dlp process at every start, and the
  status bar no longer claims the cache was cleared
- The error message for a download that ends in an unexpected status now
  reports that actual status instead of the `ERROR` value that overwrote it a
  line earlier, which made the message useless for diagnosis
- Downloads are no longer killed after 5 minutes. `download_timeout` was used as
  an absolute wall-clock deadline, so any transfer longer than it — and the
  `--extract-audio`/`--embed-thumbnail` transcodes that run after it — was
  SIGKILLed and reported as "Download timed out". It is now an inactivity
  timeout: the deadline is pushed back every time yt-dlp writes a line, so a
  download that keeps reporting progress is never killed, while a silent or hung
  process still times out
- Cancelling or timing out a download no longer leaves an orphaned `ffmpeg`
  behind. yt-dlp is now spawned in its own process group and every signal
  (Stop, timeout, shutdown) targets the whole group, so the `ffmpeg` helpers
  yt-dlp spawned stop instead of keeping their inherited output pipe open and
  muxing into the download directory
- The concurrent-downloads Spinbox is now `readonly`, so it can only be changed
  with the arrow keys (1-4); typing `3x` left an `IntVar` holding a
  non-numeric value and raised an uncaught `TclError`
- `_on_concurrent_change()` ignores a non-numeric value instead of raising
- `tests/unit/test_config.py` no longer reads the real
  `~/.config/youmudow/config.json`; default-value assertions previously failed
  depending on the developer's own settings

## [1.2.0] - 2026-09-10

### Added

- **CLI**: `youmudow-cli` with `download` (--format, --quality, --output,
  --skip-metadata) and `search` (--limit) subcommands, reusing the same
  services as the GUI
- `DownloadQueue.has_url()` short-circuits the duplicate check without copying
  the whole queue on every `add` call
- `StateManager.get_snapshot()` uses shallow copies instead of `copy.deepcopy`
  (~5.6x faster on queue-sized snapshots)
- `DownloadService` wakes its queue dispatcher immediately when a worker
  finishes, on `clear_queue()` and on `stop()`, instead of relying solely on
  poll timeouts
- Log terminal buffer is now bounded (`max(5 * max_lines, 1000)`); long
  sessions cannot grow it unbounded
- Packaged app icon (`ui/icon.py`) — previously in an unpackaged `assets/`
  directory and never loaded
- Makefile: `make install/run/test/coverage/lint/format/typecheck/check`
- Pre-commit hooks (ruff lint + format, trailing whitespace, YAML checks)
- Architecture documentation (`docs/architecture.md`)
- Screenshots in `docs/screenshots/`

### Changed

- `DownloadService.start()`/`stop()` serialized by a dedicated `_lifecycle_lock`
  — a `start()` racing a `stop()` either wins completely or loses completely,
  so worker threads are never orphaned
- Download activation is now event-driven: a video moves to active only when
  the service reports it started, keeping `StateManager` consistent with the
  service queue
- `DownloadService.stop()` is thread-safe, idempotent and reports workers that
  refuse to stop; downloads restart cleanly after stop
- Duplicate queue entries (same URL already queued/active) are silently
  ignored; finished downloads can still be re-queued for retry
- Cancelling a queued video now closes its lifecycle: removed, marked
  `CANCELLED`, emits one idempotent `CANCELLED` event
- `StateManager.add_to_queue` mirrors the service's duplicate-URL guard
- Centralized format/quality sets (`SUPPORTED_FORMATS`, `SUPPORTED_QUALITIES`)
  in `domain/validators.py`, reused by the CLI, the GUI detail panel and the
  adapter
- `DownloadService` worker events are gated on `run_event` — lingering workers
  cannot paint progress after `stop()`
- Terminal events matched by object identity, so a stale same-URL event from a
  previous run cannot corrupt a new download
- `--no-check-certificate` is no longer hardcoded; `YtdlpConfig.verify_certificates`
  defaults to `True` and is configurable
- PyInstaller bundle: hidden imports trimmed, Pillow reduced to JPEG/PNG/GIF/WebP
  plugins via `hook-PIL.Image.py`, `--strip` on non-Windows, lazy module
  exclusions. Linux onefile: ~44 MB → ~14.5 MB, startup ~0.32 s
- CI split into parallel `lint` / `typecheck` / `test` (Python 3.10–3.12) /
  `build` jobs
- Centralized logging with console + optional file handler
- EventBus trimmed to log events only (`LOG_OUTPUT`, `LOG_CLEAR`) with typed
  `LogEvent`
- History stores the real output file path (with extension)
- Playlist fetching applies the limit before enumerating the full playlist
- `AppConfig.get`/`get_search_history` typed; `get_str` helper added
- `AppController.reset()` preserves configured concurrency, output path and log
  callback across the fresh service instance
- yt-dlp success with no attributable output file now reports `ERROR` instead of
  a bare `DONE`

### Fixed

- `DownloadService.download_now` no longer leaks adapter exceptions as phantom
  active downloads — failures map to `ERROR` and emit an `ERROR` event
- Deadlock when a download event callback called `stop()`/`add_to_queue`
  (STARTED was broadcast while holding the service lock)
- Late worker events after `stop()` are now dropped once the service is stopped
- A terminal `COMPLETED` was emitted even when a download did not end in `DONE`
  — unknown/partial statuses now map to `ERROR`
- Terminal events for videos no longer active (duplicates or leftovers from a
  previous run after restart) are dropped instead of corrupting the state
- Output resolution could mistake a pre-existing file for the new download;
  only files created during the run are considered
- Reader thread could stay alive if the subprocess died without closing stdout
- Huge playlists were fully enumerated even with a small limit
- CLI accepted invalid formats/qualities and unauthenticated-scheme URLs;
  now validates and returns 130 on Ctrl+C
- `max_retries=0` produced zero attempts (now treated as one attempt)
- App icon never displayed because `assets/` was outside the package
- Cancellation could leave a download stuck in ERROR instead of CANCELLED

### Removed

- Dead `InvalidUrlError` and `ConfigurationError` exceptions (never raised or
  caught; hierarchy is now `YouMuDowError` → `DownloadError` → `YtDlpError` →
  `YtDlpNotFoundError`)
- Unused `LogTerminal.append_separator()`/`set_auto_scroll()` methods
- `scripts/run_dev.py` (not referenced by Makefile, CI or docs; `make run`
  provides the same command and works in a fresh clone)
- Redundant `tests/unit/.gitkeep` and unused `error_video` pytest fixture

## [1.1.0] - 2026-05-21

### Added
- **Multi-site support**: Now accepts any URL (YouTube, SoundCloud, Vimeo, Twitter, 1000+ sites)
- **Light/Dark theme toggle**: Ctrl+T toggles between themes; preference saved to config
- **App icon**: Base64-encoded PNG icon with download arrow
- **GitHub Pages**: Project website at docs/index.html
- **Dependabot**: Weekly updates for pip and GitHub Actions
- **Bump version script**: scripts/bump_version.py for automated versioning
- **CI badge**: Dynamic badge in README

### Changed
- **Widget architecture restored**: search_bar.py, results_table.py, detail_panel.py, status_bar.py extracted from window.py (623 lines vs 1666)
- Updated placeholder text: "Search or paste URL (YouTube, SoundCloud, Vimeo...)"
- Updated About dialog with multi-site description
- Updated app description to "Music & Video Downloader"
- `check_browser_profile`/`get_fallback_browser` restored in ytdlp adapter

### Fixed
- `is_supported_url` replaces `is_valid_youtube_url` for clipboard detection on startup
- Search now validates URLs using multi-site validator

## [1.0.0] - 2026-05-20

### Added
- Real-time download progress (fixed: progress was shown only after completion)
- Queue panel visible in UI with status, title and progress columns
- Right-click context menu on queue items (Remove, Open in browser)
- Thumbnail preview in detail panel using Pillow
- Persistent configuration saved to ~/.config/youmudow/config.json
  (output folder, format, quality, cookies, window geometry)
- System notifications on download completion (Linux/macOS/Windows)
- "Open Folder" button to open output directory after download
- "Add All to Queue" button for playlist results
- Clipboard URL detection on app startup
- Rate limit validation before download
- Retry button for failed downloads
- yt-dlp auto-updater (Help > Update yt-dlp)
- yt-dlp version check on startup with warning if not found
- Export logs to .txt file (File > Export Logs)
- About dialog with app version and yt-dlp version
- App version shown in window title
- PyInstaller build scripts (scripts/build.py, scripts/package.py)
- GitHub Actions CI and release workflows

### Fixed
- download_now() was blocking the UI thread during downloads
- COMPLETED event never emitted when using queue mode
- Progress callbacks fired after download finished instead of in real-time
- cancel_video() was accessing private queue internals directly
- Busy-wait loop using threading.Event() instead of time.sleep()
- --add-metadata deprecated flag replaced with --embed-metadata
- Unreachable code in get_unique_filename()
- Type hint callable -> Callable in window.py
- Duplicate pathlib import in ytdlp_adapter.py
- Default output path used Desktop which doesn't exist on Linux
- StateManager callbacks fired while holding the RLock
- Exceptions in EventBus handlers were silently swallowed
- Unused imports removed across multiple modules
- Window geometry restoration could place window off-screen
- Browser saved in config might not be installed on restore

### Changed
- Default output path: ~/Music/YouMuDow (Linux/macOS), ~/Desktop/YouMuDow (Windows)
- DownloadQueue now has a proper remove() method
- Notifications fuera del lock en StateManager

## [0.2.1] - 2026-04-01

### Added
- **URL Search Improvements**:
  - Search by YouTube URL now works correctly
  - URL parameter handling fixed (extracts base URL when additional params present)
  - Cancel button for long-running URL searches
- **Keyboard Shortcuts**:
  - `Ctrl+Enter` - Search
  - `Ctrl+D` - Download selected video
  - `Ctrl+Q` - Add to queue
  - `Ctrl+L` - Focus search field
  - `Ctrl+N` - Clear search field
  - `Escape` - Cancel current operation
- **Auto-replace URL on Paste**:
  - When pasting a YouTube URL, previous content is cleared automatically

### Fixed
- Search by URL returning None due to extra parameters in URL
- Video not auto-selected after URL search (Download/Queue buttons now work)
- Terminal not showing all logs without Debug Mode enabled

## [0.2.0] - 2026-04-01

### Added
- **Cookie Authentication**:
  - Browser cookies support (Chrome, Firefox, Edge, Brave, Opera, Vivaldi, Chromium)
  - Multi-profile detection and selection (`browser:profile` syntax)
  - Cookies file import (.txt Netscape format)
  - Automatic fallback browser detection
  - Retry without cookies on authentication failure
- **Download Options**:
  - Rate limiting (`--limit-rate`, e.g., 1M, 500K)
  - Chapter splitting (`--split-chapters`)
  - Multi-language subtitles support
- **UI Improvements**:
  - Show only installed browsers in dropdown
  - Profile dropdown auto-updates on browser change
  - Rate limit input with validation
- **Testing**:
  - 111 unit tests (previously 74)
  - New test suite for ytdlp_adapter
  - Browser and profile functionality tests

### Fixed
- Profile dropdown not populating when restoring saved video
- Thread safety in output handling
- Hardcoded browser list (now uses constant)
- Configurable max_retries and download_timeout
- Path logging security (now logs filename only)

## [0.1.0] - 2024-01-01

### Added
- Initial project structure
- Basic application skeleton
