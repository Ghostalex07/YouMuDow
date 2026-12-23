# YouMuDow Development Guide

## Environment

Use the project virtual environment (`.venv`, Python 3.12):

```bash
.venv/bin/python -m pip install -e ".[dev]"
```

`xvfb-run` is optional: CI installs it, and a local desktop session only needs
`DISPLAY` (for example `DISPLAY=:0`).

## Running Tests

```bash
# Full suite with the coverage gate (100 % of statements)
DISPLAY=:0 .venv/bin/python -m pytest --cov=youmudow

# One file
.venv/bin/python -m pytest tests/unit/test_validators.py -q

# UI integration tests
DISPLAY=:0 make test-ui PYTHON=.venv/bin/python

# Every gate that CI runs
make ci PYTHON=.venv/bin/python

# Opt-in end-to-end runs against the local fake server
YOUMUDOW_E2E=1 .venv/bin/python -m pytest tests/e2e -q
```

## Running the Application

```bash
# Development mode
PYTHONPATH=src .venv/bin/python -m youmudow.main

# With a specific output path
PYTHONPATH=src .venv/bin/python -m youmudow.main --output ~/Downloads

# Headless server and CLI
.venv/bin/youmudow-cli --help
```

## Code Quality

```bash
.venv/bin/ruff check src/ tests/
.venv/bin/ruff format --check src/ tests/
.venv/bin/python -m mypy
```

## Project Structure

```
src/youmudow/
├── domain/     # Pure data models, validators, formats, duplicates
├── adapters/   # yt-dlp invocation, parsing, browser profiles, JS runtime
├── services/   # Download queue, search, history, SQLite store, diagnostics
├── app/        # Controller, state manager, configuration, events, update check
├── ui/         # Tkinter window (layout/commands mixins, widgets, styles, tray)
├── cli.py      # CLI entry point; commands live in cli_commands.py
├── cli_parser.py
├── server.py   # Token-protected HTTP/SSE API over the same queue
├── main.py     # GUI entry point (single-instance lock)
└── bootstrap.py
```

Dependencies only point downwards: `domain` imports nothing from the app,
`adapters` never import `services`/`app`/`ui`, `services` never import `app`/`ui`.
`tests/unit/test_architecture.py` enforces this.

## Key Constants

- `SUPPORTED_BROWSERS` in `adapters/browser_profiles.py`
- `Colors` / `DARK_COLORS` / `LIGHT_COLORS` in `ui/styles/colors.py`
- `YtdlpConfig` in `adapters/ytdlp_adapter.py`
- `DEFAULT_SETTINGS` in `app/settings.py`

## Important Notes

- The suite must stay at 100 % statement coverage (`fail_under = 100` in
  `pyproject.toml`). Use `# pragma: no cover - reason` only for unreachable or
  platform-specific code, never to hide missing tests.
- After changing dependencies, regenerate `requirements.lock` with
  `uv pip compile pyproject.toml --extra dev --generate-hashes -o requirements.lock`.
- Native subprocesses are tracked by `adapters/ytdlp_process.py`; stop them with
  `shutdown_downloads()` (quitting the queue) or `shutdown_all()` (closing the app).
- SQLite is the live store (`youmudow.db`, WAL, `busy_timeout`); `queue.json`
  and `history.json` are legacy files imported once.
- The API token is mandatory, including on loopback; `serve()` generates and
  prints one when omitted.
- Cookie files must be in Netscape format (`.txt`), and browser profiles are
  read from standard locations (`~/.config/*` on Linux, `%LOCALAPPDATA%` on
  Windows).
- Releases are cut once per minor version from `main` with a `v*` tag; macOS
  is not built.
