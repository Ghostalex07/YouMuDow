# Robustez de subprocesos, cola y CLI — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que ningún proceso hijo sobreviva al cierre, que cancelar una búsqueda de playlist la detenga de verdad, que la cola persistida no acepte escrituras pisadas, que `_is_downloading` no pueda atascarse y que el `--help` del CLI no mienta.

**Architecture:** Un `run_capture` propio con `Popen` y un registro global de procesos da cierre y cancelación con el mismo mecanismo. La cancelación de playlist se propaga como `threading.Event` desde la ventana hasta el proceso, con un número de generación para descartar resultados tardíos. La cola gana un lock de escritura; la UI deriva su flag de descarga del `StateManager`.

**Tech Stack:** Python 3.10+, `subprocess`, `threading`, Tkinter, argparse, pytest.

**Spec:** `docs/superpowers/specs/2026-12-09-robustness-processes-queue-cli-design.md`

## Global Constraints

- Sin cambios de comportamiento en la descarga normal ni en la UI más allá de los cuatro fallos.
- Debe funcionar sin `killpg` (Windows): se mata el hijo directo.
- La suite pasa en Python 3.10/3.11/3.12 y en Windows.
- Cada fix lleva un test que falla antes del cambio.
- Cobertura mínima 87 %.

## Review Focus

- Cerrar la ventana mientras corre un `pip install` no debe dejar `pip` vivo ni bloquear la salida más de lo razonable.
- Cancelar una playlist con la petición ya en curso no debe pintar resultados después ni dejar el proceso corriendo.
- Un `flush_queue()` desde el cierre no puede perder la última entrada añadida.
- Pulsar Descargar sin nada que descargar no puede dejar los botones deshabilitados.
- `run_capture` sin `cancel_event` debe seguir bloqueando y devolviendo la salida completa, como hoy.

---

### Task 1: `run_capture` con registro y cancelación

**Files:**
- Modify: `src/youmudow/adapters/ytdlp_process.py`
- Test: `tests/unit/test_ytdlp_process.py` (crear)

**Interfaces:**
- Consumes: `terminate_process_group(process)` ya existe.
- Produces:
  - `CANCELLED_RETURNCODE: int = -3`
  - `run_capture(args: list[str], timeout: int, cancel_event: threading.Event | None = None) -> subprocess.CompletedProcess[str]`
  - `shutdown_all(timeout: float = 2.0) -> None`

- [ ] **Step 1: Escribir los tests que fallan**

```python
def test_run_capture_returns_output():
    result = run_capture([sys.executable, "-c", "print('hi')"], timeout=10)
    assert result.returncode == 0
    assert result.stdout.strip() == "hi"


def test_cancel_event_kills_the_process():
    event = threading.Event()
    threading.Timer(0.2, event.set).start()
    started = time.monotonic()
    result = run_capture(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        timeout=60,
        cancel_event=event,
    )
    assert result.returncode == CANCELLED_RETURNCODE
    assert time.monotonic() - started < 10


def test_shutdown_all_kills_running_capture():
    box = {}
    thread = threading.Thread(
        target=lambda: box.update(
            rc=run_capture([sys.executable, "-c", "import time; time.sleep(30)"], timeout=60).returncode
        )
    )
    thread.start()
    time.sleep(0.3)
    shutdown_all(timeout=2.0)
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert box["rc"] == CANCELLED_RETURNCODE
```

- [ ] **Step 2: Ejecutar y ver que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_ytdlp_process.py -q`
Expected: ImportError (`run_capture` no existe en ese módulo o `CANCELLED_RETURNCODE` no existe).

- [ ] **Step 3: Implementar**

`run_capture` lanza con `Popen(stdout=PIPE, stderr=PIPE, text=True, start_new_session=True)`, registra en `_LIVE` (set con `_LIVE_LOCK`) y hace polling cada 0.05 s con `time.monotonic()` comparando contra `deadline` y `cancel_event.is_set()`. Al cancelar/expirar llama `terminate_process_group(process)`, espera con `process.wait(timeout=2)` y devuelve `CompletedProcess(args, CANCELLED_RETURNCODE, stdout, stderr)`. En `finally` desregistra. `shutdown_all(timeout)` copia el registro bajo lock y termina cada proceso con `terminate_process_group`, luego `wait`. Sin `cancel_event`, el bucle sigue hasta que el proceso termina o expira; nunca levanta `TimeoutExpired`, devuelve `TIMEOUT_RETURNCODE` en ese caso. Los lectores de stdout/stderr se evitan: `communicate(timeout=0.05)` dentro del bucle recoge la salida sin bloquear el polling.

- [ ] **Step 4: Ejecutar y ver que pasa**

Run: `.venv/bin/python -m pytest tests/unit/test_ytdlp_process.py -q`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add tests/unit/test_ytdlp_process.py src/youmudow/adapters/ytdlp_process.py
git commit -m "feat: track and cancel captured yt-dlp processes"
```

---

### Task 2: Los servicios de entorno y actualización usan el registro

**Files:**
- Modify: `src/youmudow/services/environment_service.py`, `src/youmudow/services/updater_service.py`
- Modify: `src/youmudow/app/controller.py` (`close()`), `src/youmudow/cli.py` (`main` finally)
- Test: `tests/unit/test_environment_service.py`, `tests/unit/test_updater_service.py`, `tests/unit/test_controller.py`, `tests/unit/test_cli.py`

**Interfaces:**
- Consumes: `run_capture`, `shutdown_all` de Task 1.
- Produces: nada nuevo; los servicios mantienen sus firmas.

- [ ] **Step 1: Tests**

En `test_environment_service.py`: con `monkeypatch.setattr(environment_service, "run_capture", fake)` se comprueba que `install_ejs_scripts`/`repair_youtube_environment` llaman a `run_capture` (no a `subprocess.run`) y siguen invocando `on_success`.
En `test_updater_service.py`, lo mismo para `update_ytdlp` y `get_ytdlp_version`.
En `test_controller.py`: `controller.close()` llama a `shutdown_all` (monkeypatch en `controller`).
En `test_cli.py`: `main([...])` llama a `shutdown_all` al salir aunque el comando devuelva 1.

- [ ] **Step 2: Ver que fallan**

Run: `.venv/bin/python -m pytest tests/unit/test_environment_service.py tests/unit/test_updater_service.py tests/unit/test_controller.py tests/unit/test_cli.py -q`
Expected: los nuevos tests fallan.

- [ ] **Step 3: Implementar**

Sustituir cada `subprocess.run(...)` de esos dos servicios por `run_capture(args, timeout=...)` (import desde `youmudow.adapters.ytdlp_process`). `Controller.close()` llama `shutdown_all()` después de cerrar el store. En `cli.main`, envolver el despacho en `try/finally: shutdown_all()`.

- [ ] **Step 4: Ver que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_environment_service.py tests/unit/test_updater_service.py tests/unit/test_controller.py tests/unit/test_cli.py -q`
Expected: todo verde.

- [ ] **Step 5: Commit**

```bash
git add -u
git commit -m "fix: kill pip and yt-dlp helpers when the app exits"
```

---

### Task 3: Cancelar de verdad la búsqueda de playlist

**Files:**
- Modify: `src/youmudow/adapters/ytdlp_adapter.py`, `src/youmudow/services/search_service.py`, `src/youmudow/app/controller.py`, `src/youmudow/ui/window_search.py`
- Test: `tests/unit/test_ytdlp_adapter.py`, `tests/unit/test_controller.py`, `tests/unit/test_window_state.py` (o nuevo `test_window_search.py`)

**Interfaces:**
- Produces:
  - `YtdlpAdapter.get_playlist_videos(url, limit=50, start=1, cancel_event: threading.Event | None = None)`
  - `SearchService.get_playlist(url, limit=50, start=1, cancel_event: threading.Event | None = None)`
  - `Controller.search_playlist(url, limit=None, start=1, cancel_event=None)`
  - `Controller.cancel_search()` activa el evento de la búsqueda en curso.

- [ ] **Step 1: Tests**

```python
def test_cancel_search_stops_the_playlist_fetch(controller, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        controller._search_service,
        "get_playlist",
        lambda url, limit, start, cancel_event=None: captured.setdefault("event", cancel_event) or [],
    )
    controller.search_playlist("https://x.test/list", limit=10, start=1)
    assert captured["event"] is not None
```
En `test_window_search.py`: `cancel()` deja la generación avanzada y un `done()` tardío no pinta resultados.
En `test_ytdlp_adapter.py`: `get_playlist_videos(..., cancel_event=e)` pasa `e` a `run_capture` (mock).

- [ ] **Step 2: Ver que fallan**

Run: `.venv/bin/python -m pytest tests/unit/test_ytdlp_adapter.py tests/unit/test_controller.py tests/unit/test_window_search.py -q`

- [ ] **Step 3: Implementar**

- Adapter: acepta `cancel_event` y lo pasa a `run_capture`.
- `SearchService.get_playlist`: ídem.
- `Controller`: `self._search_cancel = threading.Event()` al empezar una búsqueda (`search`, `search_url`, `search_playlist`); `cancel_search()` lo activa. `search_playlist` recibe el evento (por defecto el de la búsqueda en curso) y lo pasa al servicio.
- `WindowSearch`: `self._generation = 0`; cada `request_page` captura `generation`; `cancel()` incrementa `_generation` y llama `cancel_search()`; `done` solo aplica si `generation == self._generation`.

- [ ] **Step 4: Ver que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_ytdlp_adapter.py tests/unit/test_controller.py tests/unit/test_window_search.py -q`

- [ ] **Step 5: Commit**

```bash
git add -u
git commit -m "fix: cancel an in-flight playlist fetch"
```

---

### Task 4: Escritura de cola sin carrera

**Files:**
- Modify: `src/youmudow/services/download_service.py`
- Test: `tests/unit/test_download_service.py`

**Interfaces:**
- Produces: atributo `_write_lock`; `_flush_queue` lo usa.

- [ ] **Step 1: Test**

```python
def test_concurrent_flushes_do_not_lose_the_newer_snapshot(service, monkeypatch):
    # save_queue lento: la primera escritura se queda dentro mientras la
    # segunda ya tiene un snapshot más nuevo.
```
El test encadena dos llamadas a `_flush_queue` con un `save_queue` que bloquea la primera hasta que la segunda ha tomado su snapshot, y comprueba que el fichero final contiene las dos entradas.

- [ ] **Step 2: Ver que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_download_service.py -q`

- [ ] **Step 3: Implementar**

`self._write_lock = threading.Lock()` en `__init__`; `_flush_queue` toma `_write_lock` para todo el cuerpo (dirty check, snapshot y escritura), manteniendo `_persist_lock` solo para el flag.

- [ ] **Step 4: Ver que pasa**

Run: `.venv/bin/python -m pytest tests/unit/test_download_service.py -q`

- [ ] **Step 5: Commit**

```bash
git add -u
git commit -m "fix: serialize queue persistence so writes cannot clobber each other"
```

---

### Task 5: `_is_downloading` derivado del estado

**Files:**
- Modify: `src/youmudow/ui/window.py`, `src/youmudow/ui/window_state.py`
- Test: `tests/unit/test_window_state.py`, `tests/unit/test_window_smoke.py`

**Interfaces:**
- Produces: `MainWindow._is_downloading` como propiedad de solo lectura.

- [ ] **Step 1: Test**

```python
def test_is_downloading_follows_the_state_manager():
    window = _window()  # con controller.state.state = AppState.IDLE
    assert window._is_downloading is False
```
Y en `test_window_state.py`: aplicar un snapshot DOWNLOADING/IDLE ya no asigna el atributo (el mock no debe recibir el set).

- [ ] **Step 2: Ver que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_window_state.py tests/unit/test_window_smoke.py -q`

- [ ] **Step 3: Implementar**

Añadir en `MainWindow`:
```python
@property
def _is_downloading(self) -> bool:
    return self._controller.state.state is AppState.DOWNLOADING
```
Borrar `self._is_downloading = ...` de `window.py` (5 sitios) y de `window_state.py` (3 sitios). En `_on_start_queue`, quitar el guardia `if self._is_downloading: return` (el servicio ya es idempotente).

- [ ] **Step 4: Ver que pasa**

Run: `.venv/bin/python -m pytest tests/unit -q`

- [ ] **Step 5: Commit**

```bash
git add -u
git commit -m "fix: derive the downloading flag from the app state"
```

---

### Task 6: CLI que dice la verdad

**Files:**
- Modify: `src/youmudow/cli_parser.py`, `src/youmudow/cli.py` (si hace falta)
- Test: `tests/unit/test_cli.py`

**Interfaces:**
- Produces: `_retries_type(value: str) -> int` que valida 0..5.

- [ ] **Step 1: Tests**

```python
def test_retries_out_of_range_is_rejected():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["download", "https://x.test/a", "--retries", "9"])


def test_help_mentions_queue_run():
    help_text = build_parser().format_help() + build_parser().parse_args(["queue", "--help"])
```
(El segundo se resuelve capturando `SystemExit` de `--help` y leyendo stdout; `capsys`.)

- [ ] **Step 2: Ver que fallan**

Run: `.venv/bin/python -m pytest tests/unit/test_cli.py -q`

- [ ] **Step 3: Implementar**

- `--token`: «si lo omites se genera uno y se imprime al arrancar».
- `queue`: help que mencione `list`, `add` y `run`; `urls` acorde.
- Copias de `-v/-q/--no-color`: `help=argparse.SUPPRESS`.
- `--retries`: `type=_retries_type`.
- `epilog` con ejemplos en la raíz, `download`, `serve` y `library` (`formatter_class=argparse.RawDescriptionHelpFormatter`).

- [ ] **Step 4: Ver que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_cli.py -q`

- [ ] **Step 5: Commit**

```bash
git add -u
git commit -m "docs: make the CLI help match what the tool does"
```
