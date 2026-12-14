# YouMuDow — Backlog técnico

## Estado actual (2026-12-14, 1.32.0) — leer esto primero

La 1.32.0 cierra la tanda de producto y calidad:

- CLI: `settings get/set/list/unset/reset`, `queue rm`, `queue export`,
  `history rm`, `download --list-formats`, y los comandos movidos a
  `cli_commands.py` (el `cli.py` es solo el despacho).
- Interfaz: pegar/arrastrar varias URLs encola el lote, aviso de escritorio al
  terminar la cola (`notify_when_done`), copiar URL/comando yt-dlp desde la
  cola, y Pause/Resume + Open downloads folder en la bandeja.
- Calidad: 100 % de sentencias cubiertas (gate `fail_under = 100`, sin medir
  ramas) con tres `pragma: no cover` justificados; suite verde en Linux,
  Windows y Pillow mínimo; los tests de polling esperan eventos.
- Distribución: `requirements.lock` con hashes, atestación de procedencia,
  `SOURCE_DATE_EPOCH`, workflow E2E semanal, `make ci`, pre-commit y modo
  portable documentado.

Sigue fuera, por no ser ejecutable aquí: firma de Windows (sin certificado),
builds bit a bit reproducibles con PyInstaller, E2E con red en cada PR, macOS
y Windows Job Objects (requiere la API `Win32_Job`; en POSIX el grupo de
procesos ya cubre el caso).

## Cobertura de tests (2026-12-14)

La suite cubre el 97 % de las sentencias. Las líneas que quedan son casi todas
ramas defensivas de Tk (`after_cancel`/`configure` sobre widgets ya destruidos,
guards `is not None` de la ventana) y `except` de cierre de procesos; cubrirlas
requiere mocks tan profundos que el test deja de probar comportamiento. El plan
para llegar al 100 % es marcarlas con `# pragma: no cover` y su motivo, medir
solo sentencias (sin `--cov-branch`) y subir `fail_under` entonces.


> Punto de partida: `main` @ `2edf772` (merge del PR #35, 2026-11-13).
> Suite: 727 tests en verde. `ruff` + `mypy` (estricto también en `youmudow.ui.*`) + `pytest` verdes en CI.
> Este documento recoge lo que **quedó pendiente** tras las revisiones de código de la
> modernización (PR #34) y del tipado de la UI (PR #35), más los riesgos detectados
> durante el trabajo. No es una lista de deseos: todo lo marcado como **verificado**
> se comprobó en el código o en una ejecución real.

## Estado actual (2026-12-13, 1.31.7) — leer esto primero

Hecho en esta ronda:

- **B3**: recuperación real comprobada (proceso matado con `os._exit` tras un
  commit), base corrupta movida a `.db.corrupt` y recreada, y **B4** completo con
  bloqueo de instancia única (`youmudow.lock`, `flock`/`msvcrt`).
- **C4**: permisos `0600` para `youmudow.log` y `youmudow.db`.
- **C5**: SSE con `Last-Event-ID` y replay de los últimos 256 eventos.
- **B10**: integración/UI en Windows CI y dos tests más de ventana cerrándose.
- **P4**: `requirements.lock` con hashes validado en CI, `SOURCE_DATE_EPOCH` y
  `PYTHONHASHSEED=0` en los builds, y E2E opt-in con descarga real (`YOUMUDOW_E2E=1`).
- Extras: suelo de cobertura 88 % y `license` SPDX con setuptools 77.

Sigue pendiente: firma de Windows (necesita certificado), builds bit a bit
reproducibles (PyInstaller no lo garantiza), descargas E2E en CI (red y
servicios externos) y macOS (fuera por decisión del proyecto).

## Estado actual (2026-12-13, 1.31.6) — leer esto primero

Hecho en la rama `chore/backlog-1.31.6`:

- **B4** — SQLite fija `PRAGMA busy_timeout=5000` de forma explícita. La
  instancia única de la aplicación sigue pendiente (requiere un lock de
  proceso aparte).
- **B5** — cerrado con test de regresión: `stopping` se activa antes de
  `shutdown()`, los hilos SSE salen en ~1 s y `server_close()` los une.
- **B6** — `queue_id` se persiste en el JSON y en el payload SQLite; el
  servidor arranca su contador por encima del id restaurado más alto.
- **C1** — traducidas las cadenas que quedaban en inglés en el historial y
  el diálogo About.
- **C2** — `PATCH /api/settings` rechaza rutas relativas o con NUL; el
  borrado de duplicados solo toca ficheros dentro de la carpeta de salida.
- **C3** — `make_server` exige token incluso en loopback.
- **C6** — el enlace de actualización solo se abre si es una página de
  releases de github.com; en cualquier otro caso se usa la página del
  repositorio.
- **C7** — icono propio (`assets/youmudow.ico`), pasado a PyInstaller, y
  `pyinstaller` subido a 6.22.3.
- **P4 (parcial)** — el release atestigua la procedencia de los tres
  artefactos con `actions/attest-build-provenance`.

Sigue pendiente: firma de Windows (necesita certificado), lockfile con
hashes, builds reproducibles y E2E con descargas reales.

## Estado actual (2026-12-13) — leer esto primero

> Base: release 1.31.5 (A1–A3 entraron antes, en el PR #87). La suite y la
> cobertura se comprueban al cerrar cada tanda; `ruff`/`mypy` limpios.
>
> **Hecho desde el estado de 2026-12-10:**
>
> - **A4**: `DownloadQueue.add_many_if_new()` encola un lote en una pasada
>   O(n) y `DownloadService.add_multiple()` persiste y notifica una sola vez.
> - **A5**: `DownloadQueue.add_if_new()` comprueba y añade bajo el mismo lock;
>   dos hilos que añaden la misma URL producen una sola entrada.
> - **A6**: `queue_store.video_from_dict()` descarta URLs que no sean http(s) y
>   `YtdlpAdapter.download()` rechaza cualquier URL no soportada antes de
>   construir el argv.
> - **A7**: el servidor HTTP aplica `CLIENT_TIMEOUT = 30 s` a cada socket y
>   limita a 64 las conexiones simultáneas.
> - **B1**: `StateManager.requeue_interrupted()` devuelve a la cola los vídeos
>   que el servicio reencola tras un Stop, sin duplicar filas.
> - **B2**: un evento terminal (COMPLETED/ERROR/CANCELLED) desplaza un progreso
>   cuando la cola SSE está llena, en vez de perderse.
> - **B8**: CI y release usan acciones con Node 24 (`checkout@v5`,
>   `setup-python@v6`, `upload-artifact@v6`, `download-artifact@v7`,
>   `action-gh-release@v3`).
> - **B9**: README, README.es y SECURITY describen Linux/Windows, SQLite como
>   almacén activo y las versiones 1.31.x; macOS y los JSON ya no se anuncian.
>
> **Siguen pendientes:** B3–B7, B10, C1–C7 y P4. Las secciones de abajo
> conservan su descripción original; comprobar el estado en este bloque antes
> de ponerse con una.

## Estado anterior (2026-12-10) — histórico

> Base: `main` @ `a6ef514` (release 1.31.4). Suite: 1.248+ tests, cobertura de
> ramas 88,37 %, `ruff`/`mypy` limpios, `pip-audit` sin CVEs conocidos.
>
> Las entradas de las secciones siguientes son **histórico**: se escribieron
> sobre `2edf772` (2026-11-13, 727 tests) y varias ya están resueltas
> (cobertura, `fsync` del directorio, release probado). No las borro porque
> conservan contexto útil; el trabajo pendiente real es el de esta sección.

### A1–A3 — hechas (rama `fix/robustness-a1-a3`)

- **A1**: los eventos hacia Tkinter pasan por `TkEventPump` (`ui/background.py`);
  los hilos productores solo encolan, el hilo principal drena con `after()`.
- **A2**: el cierre pide cancelación, ejecuta el shutdown en un hilo aparte y
  destruye la ventana cuando termina; la UI sigue respondiendo y muestra un
  overlay si tarda más de 150 ms.
- **A3**: `run_capture()` y `run_process()` registran sus procesos mediante
  `_tracked()`; las descargas van a un registro propio (`_DOWNLOADS`) para que
  parar la cola no mate búsquedas en vuelo, y `DownloadService.stop()` usa un
  deadline compartido y mata los procesos de los workers que no terminan.
  Tras `stop()` el servicio sella los eventos: ningún callback puede escribir
  en la UI ni en SQLite después de que el cierre haya empezado.

### P1 — pendiente

#### A4 — Encolado por lotes O(n²)

- **Dónde:** `app/controller.py` (alta por URL), `app/state.py` (`add_to_queue`
  notifica y persiste por cada entrada), `ui/window_actions.py` (pegar lote).
- **Por qué:** encolar 500 URLs tarda ~416 ms y 1.000 ~1.592 ms; el coste crece
  al cuadrado porque cada alta recorre la cola y emite un snapshot completo.
- **Arreglo:** API `add_many(videos)` que valide y añada bajo un solo lock,
  notifique una vez y persista una vez. Mantener `add_to_queue` como envoltorio.
- **Tests:** 1.000 URLs por debajo de un umbral fijo, un único `on_change`,
  una única escritura de cola, misma semántica de duplicados que hoy.
- **Depende de:** A5 (comparten la comprobación de duplicados).

#### A5 — Alta atómica de URLs para evitar duplicados

- **Dónde:** `app/state.py` (`add_to_queue`), `services/download_service.py`
  (`_queue.has_url` antes de `add`).
- **Por qué:** el patrón comprobar-y-añadir no es atómico frente a dos hilos
  (UI y servidor HTTP); dos peticiones simultáneas pueden encolar la misma URL.
- **Arreglo:** añadir dentro del lock existente devolviendo si se insertó; que
  los llamadores usen ese resultado en vez de comprobar antes.
- **Tests:** dos hilos con la misma URL dejan una sola entrada; el segundo
  llamador recibe `False`; no se pierde ninguna URL distinta.
- **Depende de:** nada.

#### A6 — Validar URLs deserializadas (inyección de argumentos)

- **Dónde:** `services/queue_store.py` (`video_from_dict`), `adapters/ytdlp_args.py`
  (la URL va al argv), `adapters/ytdlp_adapter.py`.
- **Por qué:** una cola persistida manipulada puede contener
  `--exec=<comando>` como «URL»; yt-dlp lo interpreta como opción. Requiere
  escritura local, pero el arreglo es barato.
- **Arreglo:** validar con `is_supported_url()` al restaurar y antes de construir
  el argv; rechazar valores que empiecen por `-`. Descartar la entrada con log.
- **Tests:** URL `--exec=...` rechazada al restaurar; URL no http(s) rechazada;
  una cola legítima se restaura igual; el argv no contiene tokens de opción.
- **Depende de:** nada.

#### A7 — Timeout y límite de conexiones HTTP

- **Dónde:** `server.py` (`_Handler`, `make_server`).
- **Por qué:** sin `timeout` de socket ni tope de conexiones, un cliente lento
  (slowloris) puede abrir hilos indefinidamente; `ThreadingHTTPServer` no limita.
- **Arreglo:** `timeout` de lectura en el handler (cerrar si expira) y un
  semáforo de conexiones simultáneas con 503 al superar el límite; excluir SSE
  del cómputo de tiempo o usar un timeout mayor.
- **Tests:** cliente que no envía body no bloquea a otro; el exceso devuelve
  503; SSE sigue funcionando; el 400 por body grande se mantiene.
- **Depende de:** B5 (cierre ordenado de hilos).

### P2 — pendiente

#### B1 — Sincronizar la UI después de Stop

- **Dónde:** `services/download_service.py` (`stop`), `app/state.py` (`stop_all`).
- **Por qué:** los pendientes reencolados por `stop()` no llegan a la UI hasta
  el siguiente cambio; tras pulsar Stop la cola puede verse vacía.
- **Arreglo:** emitir un `QUEUE_UPDATED`/snapshot de resincronización al final de
  `stop()`, después de reencolar y persistir.
- **Tests:** con 3 pendientes, tras `stop()` la instantánea los muestra.

#### B2 — Evitar perder eventos COMPLETED durante el cierre

- **Dónde:** `services/download_service.py` (`stop`, emisión de COMPLETED),
  `ui/window_state.py`.
- **Por qué:** un COMPLETED emitido mientras se cierra puede llegar después de
  que la ventana se destruya y no registrarse en historial.
- **Arreglo:** decidir el destino del evento antes de cerrar la ventana: escribir
  el historial en el servicio (no en la UI) o drenar la cola de eventos antes
  de `destroy()`.
- **Tests:** descarga que termina justo al cerrar aparece en el historial.

#### B3 — Persistencia y recuperación de errores

- **Dónde:** `services/download_service.py` (`_flush_queue`), `services/library_store.py`.
- **Por qué:** un fallo de escritura (disco lleno, permisos) se registra pero el
  estado «dirty» puede perderse; no hay reintento.
- **Arreglo:** reintentar con backoff acotado, conservar el flag dirty y exponer
  el fallo en la UI/CLI.
- **Tests:** store que falla una vez y luego acepta → la cola acaba escrita;
  fallo permanente → el flag sigue dirty.

#### B4 — SQLite multiinstancia y `busy_timeout`

- **Dónde:** `services/library_store.py`.
- **Por qué:** dos instancias de la app comparten `youmudow.db`; sin
  `busy_timeout` la segunda recibe `database is locked` de inmediato.
- **Arreglo:** `PRAGMA busy_timeout=5000` y, opcionalmente, aviso de instancia
  ya abierta.
- **Tests:** dos conexiones, una con transacción abierta, la otra espera y
  termina; sin excepción.

#### B5 — Cierre ordenado de los hilos del servidor

- **Dónde:** `server.py` (`serve`, `ThreadingHTTPServer`).
- **Por qué:** `daemon_threads=True` y `shutdown()` no esperan a los handlers;
  pueden usar el store ya cerrado.
- **Arreglo:** contar peticiones activas y esperarlas (con timeout) antes de
  cerrar el store; SSE se cierra con un evento de parada.
- **Tests:** petición lenta en curso, `serve()` no cierra el store hasta que
  termina; el apagado no se cuelga.

#### B6 — IDs persistentes de cola

- **Dónde:** `services/queue_store.py`, `app/state.py` (`_assign_queue_id`),
  `server.py` (`next_queue_id`).
- **Por qué:** al restaurar, las entradas muestran id 0 y `DELETE /api/queue/0`
  puede cancelar la primera entrada restaurada; el contador se reinicia.
- **Arreglo:** persistir el id en `video_to_dict`/`video_from_dict` y calcular
  el siguiente como `max(id)+1`.
- **Tests:** restaurar conserva ids; borrar por id afecta a la entrada correcta.

#### B7 — Corregir las dos violaciones de arquitectura

- **Dónde:** `services/diagnostics_service.py:15` (importa `app.config`),
  `adapters/ytdlp_args.py:162` (importa `services.environment_service`).
- **Por qué:** rompen la regla documentada en `docs/architecture.md`; la segunda
  existe para evitar un import circular, síntoma de límites mal cortados.
- **Arreglo:** mover rutas/constantes de config a un módulo neutral (p. ej.
  `paths.py`) e inyectar el flag de JS runtime como parámetro en `build_base_args`.
- **Tests:** test de dirección de imports por AST; los flujos actuales siguen
  verdes.

#### B8 — Endurecer CI/CD

- **Dónde:** `.github/workflows/ci.yml`, `release.yml`.
- **Por qué:** acciones pinadas por tag (mutable), `contents: write` a nivel de
  workflow, `release.yml` valida sin `--cov-fail-under`, Node 20 deprecado.
- **Arreglo:** pinar por SHA, permisos por job, aplicar el floor de cobertura en
  release, subir versiones de actions.
- **Tests:** workflow válido (`actionlint` opcional); un release de prueba.

#### B9 — Sincronizar documentación

- **Dónde:** `README.md` (macOS, JSON como almacenamiento),
  `SECURITY.md` (versiones 1.2.x), `docs/backlog.md`.
- **Por qué:** prometen soporte y almacenamiento que ya no existen.
- **Arreglo:** corregir las secciones; dejar este backlog como estado vivo y el
  histórico marcado.
- **Tests:** script que compare `pyproject.toml`/CHANGELOG/etiqueta.

#### B10 — Ampliar tests de UI

- **Dónde:** `ui/window.py` (73 %), `window_actions.py` (76 %),
  `window_menu.py` (79 %), `window_state.py` (79 %).
- **Por qué:** es la zona con menos cobertura y donde viven los flujos de menú.
- **Arreglo:** tests de acciones de menú, overlay de cierre, bandeja y atajos;
  smoke de integración en Windows.
- **Tests:** subir cada módulo por encima del 85 %.

### P3 — pendiente

#### C1 — Completar internacionalización

- **Dónde:** `ui/widgets/history_panel.py:72,178`, diálogo About,
  `i18n_catalog.py`.
- **Arreglo:** mover las cadenas al catálogo y añadir la traducción `es`.
- **Tests:** toda clave del catálogo existe en ambos idiomas.

#### C2 — Confinar borrado de duplicados y rutas de settings

- **Dónde:** `server.py` (`POST /api/library/duplicates`,
  `PATCH /api/settings`).
- **Arreglo:** aceptar solo rutas dentro del directorio de descargas configurado;
  rechazar `..` y rutas absolutas fuera.
- **Tests:** `../` y `/etc/...` rechazados; rutas válidas siguen funcionando.

#### C3 — Exigir token en `make_server`

- **Dónde:** `server.py` (`make_server`).
- **Arreglo:** generar token si falta, también en loopback, como hace `serve()`.
- **Tests:** `make_server(host="127.0.0.1", token=None)` exige cabecera.

#### C4 — Endurecer permisos de logs y SQLite

- **Dónde:** `app/logging_setup.py`, `services/library_store.py`.
- **Arreglo:** crear logs y BD con 0600 y el directorio con 0700.
- **Tests:** en POSIX, comprobar `st_mode`.

#### C5 — Gestión de eventos SSE

- **Dónde:** `server.py` (`/api/events`).
- **Arreglo:** no descartar eventos terminales aunque la cola esté llena;
  coalescer solo progreso.
- **Tests:** cliente lento recibe COMPLETED.

#### C6 — Validar `html_url`

- **Dónde:** `services/update_service.py`.
- **Arreglo:** aceptar solo `https://github.com/...` antes de `webbrowser.open`.
- **Tests:** respuestas con `javascript:` o dominio ajeno se ignoran.

#### C7 — Icono y versión de PyInstaller

- **Dónde:** `scripts/build.py`, `pyproject.toml`.
- **Arreglo:** `--icon` con un `.ico`/`.png`, subir PyInstaller a 6.22.x y
  mantener el smoke del binario.
- **Tests:** el binario de CI arranca y muestra icono (manual en Windows).

### P4 — pendiente

- Lockfile con hashes (`pip-compile`/`uv`) y auditoría reproducible.
- Atestaciones de procedencia (`actions/attest-build-provenance`).
- Firma de Windows (Authenticode) cuando haya certificado.
- Builds reproducibles (timestamps, `SOURCE_DATE_EPOCH`).
- Tests E2E con descargas reales controladas (servidor local, no YouTube).

### Notas de descartes

- El `DownloadOptions` compartido en presets quedó descartado: `apply_preset`
  solo copia valores, no muta la instancia compartida.
- La carrera de `_last_progress_notify` es benigna (como mucho un repintado
  redundante) y no merece un lock.

---

## Cómo usar este documento

- **P1** = puede afectar al usuario o romper el CI. Atender primero.
- **P2** = deuda técnica que encarece el próximo cambio.
- **P3** = pulido de UX, sin riesgo.
- Cada entrada dice *qué*, *dónde*, *por qué importa* y *cómo arreglarlo*.
- Las líneas de código pueden haberse desplazado; usa los nombres de función como ancla.

---

## P1 — Riesgos que conviene cerrar pronto

### 1. Test flaky: SIGABRT intermitente de la suite (hilo daemon + GC)

**Verificado.** En 3 sesiones distintas la suite completa abortó de forma intermitente
(`Fatal Python error: Aborted`, con el hilo principal en *Garbage-collecting*). Se
reprodujo también sobre la rama base sin los cambios, así que **es preexistente**, no
una regresión. Un caso concreto ya se corrigió (`test_startup_checks.py`, donde un
`Mock` se resolvía de forma perezosa desde un hilo daemon); el patrón general sigue ahí.

- **Dónde:** cualquier test que arranque un hilo daemon que toque objetos de Python
  mientras el hilo principal bombea el bucle de Tk. Sospechoso principal actual:
  `ThumbnailLoader` (`src/youmudow/services/thumbnail_loader.py`), que se crea por
  defecto en `DetailPanel` (ver P2.1).
- **Por qué importa:** un CI rojo aleatorio cuesta tiempo y erosiona la confianza en la suite.
- **Cómo arreglarlo:**
  1. Garantizar `ThumbnailLoader.shutdown()` en el *teardown* de todo test que construya
     un `DetailPanel`/`MainWindow`.
  2. Valorar un fixture de sesión en `tests/conftest.py` que falle si quedan hilos vivos
     (`threading.enumerate()` antes/después), para que el problema se vea como test rojo
     determinista y no como abort del intérprete.
  3. Opcional: `pytest-timeout` para acotar cuelgues.

- **✅ Arreglado (2026-11-14):** `ThumbnailLoader.shutdown()` acepta un `timeout` y hace
  `join` del hilo; `tests/conftest.py` gana la fixture autouse `_no_leaked_thumbnail_workers`,
  que espera hasta 2 s a que muera cualquier hilo `thumbnail-loader` y falla el test si
  queda vivo (el abort intermitente pasa a ser un fallo determinista). Verificado con 4
  pasadas consecutivas de la suite completa, sin abortos. Queda pendiente, si vuelve a
  aparecer, añadir `pytest-timeout`.

- **✅ Arreglado (2026-11-14) — causa real del abort del CI:** el CI seguía abortando
  (exit 134) tras el arreglo anterior. El culpable no era el `ThumbnailLoader`: en
  `show_ytdlp_version` un hilo daemon llamaba a `schedule`, y en los tests ese `schedule`
  era un `Mock`, cuyo `__call__` resuelve `inspect.signature` de forma perezosa dentro
  del hilo daemon mientras el hilo principal recolectaba basura → `Fatal Python error:
  Aborted`. Se sustituyó por la clase real `_RecordingSchedule` (lista `calls` +
  `threading.Event`) y se añadió el test de regresión
  `test_scheduler_double_is_thread_safe`, que falla si ese doble vuelve a ser un `Mock`.

- **✅ Arreglado (2026-11-14) — tercera causa, la de fondo:** el CI volvió a abortar con
  el mismo `exit 134`, y esta vez el traceback señalaba *Garbage-collecting* en un hilo
  daemon. Un hilo que recolecta nunca es el culpable; el problema es **qué** se libera
  ahí: cualquier objeto Tk. Dos fugas reales lo provocaban.
  1. `tests/unit/test_search_bar.py`: la fixture `mw` creaba `tk.Tk()` y no lo destruía.
  2. `tests/unit/test_theme_apply.py::test_treeview_styled_by_manager` construía
     `StyleManager()` sin raíz; `ttk.Style()` creaba entonces una raíz Tk implícita que
     nunca se destruía. Ahora `StyleManager(master)` y `configure_styles(colors, master)`
     aceptan la raíz y `apply_theme` se la pasa, así que no se crean raíces implícitas.
  Además `tests/conftest.py` gana la fixture autouse `_collect_tk_garbage_on_main_thread`,
  que recolecta en el hilo principal y falla el test si queda viva una raíz Tk
  (`tkinter._default_root`), convirtiendo el abort aleatorio en un fallo con nombre y línea.

### 2. El test que invoca `mypy` en subprocess acopla el job de tests al entorno de Pillow

**Verificado.** `tests/unit/test_typing.py::test_mypy_passes_on_ui_package` lanza
`python -m mypy src/youmudow/ui` dentro del job de tests. Cuando el typecheck falló por
la deriva de Pillow (ver P1.3), **los 3 jobs de tests fallaron en cascada** por este
test, no por defectos independientes.

- **Por qué importa:** un fallo de tipos tumba 4 jobs en vez de 1, y el diagnóstico se
  vuelve confuso.
- **Cómo arreglarlo:** dejar ese test solo con las aserciones de configuración
  (`pyproject.toml` sin `ignore_errors`) y mover la comprobación real de `mypy` al job
  `typecheck`, que ya lo ejecuta. Alternativa: marcarlo `@pytest.mark.slow` y excluirlo
  del job de tests.
- **✅ Arreglado (2026-11-14):** eliminado `test_mypy_passes_on_ui_package`; las
  aserciones de configuración se quedan y el typecheck real lo hace solo el job
  `typecheck`. Añadido el test guardián
  `TestNoDuplicateTypecheck::test_no_test_module_shells_out_to_mypy`, que falla si
  cualquier módulo de `tests/` vuelve a invocar mypy por subprocess.

### 3. Deriva de versión de Pillow entre local y CI

**Verificado.** `pyproject.toml` exige `Pillow>=10.0.0`, pero el entorno local de
desarrollo tiene **Pillow 9.0.1** y el CI instala **12.x**. Eso ya provocó un CI rojo:
Pillow 9 no trae `py.typed` (el `# type: ignore[import-untyped]` hace falta) y Pillow 12
sí (el ignore sobra y `warn_unused_ignores = true` lo marca). Además Pillow 12 retiró el
alias de módulo `Image.LANCZOS`.

- **Estado:** mitigado con `_lanczos_filter()` en
  `src/youmudow/ui/widgets/components/thumbnail.py`, que prefiere
  `Image.Resampling.LANCZOS` y cae al alias antiguo.
- **Por qué importa:** el entorno local no reproduce el del CI; cualquier dependencia
  nueva puede repetir el problema.
- **Cómo arreglarlo:**
  1. Recrear el entorno local con las versiones de `pyproject.toml`
     (`python -m pip install -e ".[dev]"` en un venv limpio).
  2. Fijar un rango explícito (p. ej. `Pillow>=10,<13`) y/o añadir una fila de matriz
     que pruebe la versión mínima.
- **✅ Arreglado (2026-11-14):** `pyproject.toml` fija ahora `Pillow>=10,<13`, y el job
  `test` del CI gana una fila extra (`Pillow minimum`, Python 3.10) que instala
  `Pillow>=10,<11` para probar el extremo inferior del rango.
- **✅ Arreglado (2026-11-14):** venv local recreado (`.venv`, Python 3.10.12 +
  **Pillow 12.3.0**), así que local ya casa con el CI. Suite completa, ruff, formato y
  mypy verdes con Pillow 12. Usar `.venv/bin/python` (o `source .venv/bin/activate`)
  para trabajar; el venv está gitignored y se elimina con `rm -rf .venv`.

### 4. `DetailPanel` construye un `ThumbnailLoader` real cuando no se le inyecta

**Verificado.** `src/youmudow/ui/widgets/detail_panel.py` (~línea 30):

```python
thumbnail_loader: ThumbnailLoader | None = None
...
self._thumbnail_loader = thumbnail_loader if thumbnail_loader is not None else ThumbnailLoader(...)
```

- **Por qué importa:** cualquier test que construya un `DetailPanel` sin loader crea un
  hilo daemon y escribe en el caché real del usuario (`~/.cache/youmudow`). Es la vía
  más probable hacia el flaky de P1.1.
- **Cómo arreglarlo:** hacer el loader obligatorio en el constructor (el único sitio de
  producción ya lo inyecta desde `MainWindow`), o aceptar una interfaz mínima
  (`Protocol`) y usar un doble no-op en tests.
- **✅ Arreglado (2026-11-14):** `thumbnail_loader` es ahora obligatorio en
  `DetailPanel.__init__` y se eliminó el fallback que construía un loader real; también
  sobraron los imports de `cache_dir`/`ThumbnailCache`/`ThumbnailService`. Test guardián:
  `test_widgets.py::test_detail_panel_requires_a_thumbnail_loader` (construir sin loader
  lanza `TypeError`). La fixture de tests inyecta un `Mock`.

---

## P2 — Deuda técnica (mantenibilidad)

### 1. `SearchEntry` obliga a enganchar atajos sobre su widget privado

**Verificado.** `src/youmudow/ui/widgets/search_bar.py` hace
`inner_entry = self._entry._entry` y enlaza ahí `Ctrl+Return`, `Ctrl+V`, `Ctrl+A`,
`Ctrl+BackSpace`. El componente expone `get/set/clear/focus_set`, pero no una forma
pública de añadir atajos.

- **Por qué importa:** cualquier cambio interno de `SearchEntry` rompe la barra sin que
  el compilador ni los tipos avisen.
- **Cómo arreglarlo:** añadir `SearchEntry.bind_shortcut(sequence, handler)` (o
  `bind_key`) y usarlo desde `SearchBar`.
- **✅ Arreglado (2026-11-14):** `SearchEntry.bind_shortcut()` y `SearchEntry.select_all()`
  encapsulan el `Entry` interno; `search_bar.py` ya no toca `self._entry._entry`.

### 2. El placeholder vive en la variable compartida (`search_var`)

**Verificado (decisión consciente en el PR #35).** Cuando el campo está vacío,
`search_var.get()` devuelve el texto del placeholder. Los consumidores deben usar
`get_query()`; si alguien usa `search_var` directamente, obtiene el placeholder como si
fuera una búsqueda.

- **Por qué importa:** es una trampa fácil de pisar en código futuro (p. ej. un nuevo
  atajo o una vista que lea la variable).
- **Cómo arreglarlo:** separar `query_var` (nunca contiene el placeholder) de una
  etiqueta visual de placeholder dibujada aparte, o encapsular todo acceso en
  `SearchBar.get_query()/set_query()` y no exponer `search_var`.
- **✅ Arreglado (2026-11-14):** el placeholder es ahora una `tk.Label` superpuesta
  dentro de `SearchEntry`, así que `search_var` solo contiene texto real. `get()`
  devuelve la variable sin comparaciones y el `trace` quedó reducido a refrescar
  placeholder y botón de limpiar.

### 3. `_download_service` se lee con `getattr` desde `options_panel`

**Verificado.** `src/youmudow/ui/widgets/options_panel.py`:

```python
ds = getattr(self._mw._controller, "_download_service", None)
if ds is not None:
    ds.set_max_concurrent(val)
```

`_download_service` es un atributo privado de `AppController` y no está en
`AppControllerProtocol` (decisión documentada en el ledger del PR #35).

- **Por qué importa:** si se renombra el atributo, la concurrencia deja de aplicarse en
  silencio.
- **Cómo arreglarlo:** exponer `AppController.set_max_concurrent(n: int)` público,
  añadirlo al protocolo y llamarlo directo.
- **✅ Arreglado (2026-11-14):** `AppController.set_max_concurrent()` existe y está en
  `AppControllerProtocol`; `options_panel` lo llama sin `getattr` ni `hasattr`.

### 4. El patrón *backing store + property read-only* de `MainWindow` es verboso

**Verificado.** Para satisfacer `MainWindowProtocol` (miembros `@property` read-only),
`MainWindow` guarda `_controller_impl`, `_search_bar_impl`, `_results_cards_impl`,
`_status_bar_impl`, `_history_panel_impl`, `_main_content_frame_impl`,
`_selected_video_impl`, `_notebook_widget`, `_detail_panel_widget`, `_tk_root`, y expone
una property por cada uno.

- **Por qué importa:** duplica la superficie de nombres y hace más difícil leer la clase.
- **Cómo arreglarlo:** un descriptor pequeño reutilizable (p. ej.
  `readonly_property(backing_name)`) o permitir en el protocolo atributos mutables allí
  donde la ventana realmente los reasigna.
- **✅ Arreglado (2026-11-14):** `youmudow.ui.typed.readonly_property(backing)` sustituye
  las ocho properties de una línea; `_selected_video` (setter) y `_notebook` (error si
  aún no existe) siguen como properties explícitas porque no son solo lectura.

### 5. `configure_widget()` no cubre todos los `configure()` de Tk

**Verificado.** `src/youmudow/ui/typed.py`: `configure_widget(widget, **options: str)`.
No admite `state` como `Literal` ni la forma posicional/dict, así que varios sitios
vuelven a `widget.configure(...)` directo.

- **Cómo arreglarlo:** añadir una sobrecarga que acepte `Mapping[str, Any]` y tipos
  `Literal` para `state`, o un helper `set_state(widget, enabled)`.
- **✅ Arreglado (2026-11-14):** `configure_widget(widget, options: Mapping[str, object] |
  None = None, **extra: object)` acepta la forma dict y valores no `str`; el `configure`
  interno usa un único `cast` documentado.

### 6. `write_atomic()` no hace `fsync` del directorio padre

**Verificado.** `src/youmudow/services/persistence.py`: hace `flush` + `os.fsync` del
fichero y `os.replace`, pero no sincroniza el directorio que contiene el rename.

- **Por qué importa:** en un corte de energía justo tras el rename, el directorio puede
  no estar persistido. Riesgo bajo, pero es exactamente el tipo de fallo que esta
  función existe para evitar.
- **Cómo arreglarlo:** abrir el directorio (`os.open(path.parent, os.O_DIRECTORY)`) y
  `os.fsync` tras el `os.replace` (con `try/except` para plataformas sin `O_DIRECTORY`).
- **✅ Arreglado (2026-11-14):** `_fsync_directory()` sincroniza el directorio tras el
  rename y se salta en silencio las plataformas que no permiten abrir directorios.

### 7. Cobertura por debajo del objetivo que se fijó el plan (86,6 % vs ≥87 %)

**Verificado.** La cobertura quedó en ~86,6 % en el PR #35 (86,91 % en `main` antes).
Supera el umbral duro del proyecto (`fail_under = 70`) y el baseline, pero no el ≥87 %
aspiracional del plan.

- **Cómo arreglarlo:** `PYTHONPATH=src python3 -m pytest --cov=youmudow --cov-report=term-missing`
  y cubrir las ramas con más líneas sin ejecutar (normalmente manejo de errores de
  `ThumbnailLoader`, `OptionsPanel` y `window`).
- **✅ Arreglado (2026-11-14):** cobertura **87,31 %** (4950 sentencias, 485 sin
  ejecutar). Se cubrieron el pegado de URL y el borrado de palabra en `search_bar`, la
  lectura desde disco del caché de miniaturas y la barra de progreso; `search_bar`
  subió del 73 % al cubrir sus tres ramas de pegado.

---

## P3 — UX y pulido

### 1. El desplegable de historial no se maneja con teclado

**Verificado.** `src/youmudow/ui/widgets/components/search_entry.py` enlaza en el
`Listbox` `Double-Button-1`, `Return` y `FocusOut`, pero no `Up`/`Down`/`Escape` dentro
de la lista.

- **Qué falta:** bajar/seleccionar con flechas y cerrar con `Escape` sin ratón.
- **Dónde:** `_ensure_history_listbox()`.
- **Cómo:** enlazar `<Up>`/`<Down>` para mover `selection_clear`/`selection_set` y
  `<Escape>` a `close_history()`.
- **✅ Arreglado (2026-11-14):** `<Up>`/`<Down>` recorren la lista con wrap-around y
  `<Escape>` cierra el desplegable sin cancelar la búsqueda (solo si está abierto).

### 2. No hay botón visible para limpiar la búsqueda

Hoy existe `Ctrl+N` (que ya limpia el componente y cierra el desplegable tras el fix
`fbdffb8`), pero no un control visible en la barra. Un botón "×" dentro de `SearchEntry`
sería descubrible para quien no conoce atajos.
- **✅ Arreglado (2026-11-14):** `SearchEntry` muestra un "×" solo mientras hay texto;
  al pulsarlo limpia el campo, cierra el desplegable y devuelve el foco.

### 3. No hay forma de vaciar el caché de miniaturas

**Verificado.** `ThumbnailCache` (`src/youmudow/services/thumbnail_cache.py`) está
acotado por número de entradas (`max_entries=200`) y borra el fichero del LRU al
expulsar, pero no hay acción de usuario ni comando para vaciarlo, ni un tope en bytes.

- **Cómo:** añadir "Clear thumbnail cache" al menú (junto a las acciones de
  mantenimiento) y, opcionalmente, un tope de tamaño total.
- **✅ Arreglado (2026-11-14):** `ThumbnailCache.clear()` borra memoria y ficheros, y
  `File > Clear Thumbnail Cache` lo invoca y deja "Thumbnail cache cleared" en la barra
  de estado. El tope en bytes que faltaba quedó en P3.6 (ya arreglado).

### 4. Miniaturas sin reintento

Si la descarga de una miniatura falla (red, 404), la tarjeta se queda sin imagen hasta
que se vuelve a buscar. Un reintento manual (clic derecho → "Retry thumbnail") o
automático con backoff sería suficiente.

- **✅ Arreglado (2026-11-14):** `ResultsCards` reintenta una vez cada miniatura fallida
  tras 1,5 s y descarta el reintento si la tarjeta ya apunta a otra URL.

### 5. Estados de error poco explícitos en las tarjetas

Las tarjetas muestran título/uploader/duración; un fallo de metadatos deja campos
vacíos sin explicación. Valorar un estado por tarjeta ("metadata unavailable").

- **✅ Arreglado (2026-11-14):** una tarjeta sin título muestra "Untitled video" y una sin
  uploader ni duración muestra "Metadata unavailable" en lugar de una línea vacía.

### 6. El caché de miniaturas no tiene tope en bytes

`ThumbnailCache` acota por número de entradas (`max_entries=200`), pero no por tamaño
total: 200 miniaturas grandes pueden ocupar más de lo esperado.

- **Cómo:** llevar la cuenta de bytes escritos y expulsar del LRU hasta bajar del tope,
  o comprobar el tamaño del directorio al arrancar.
- **✅ Arreglado (2026-11-14):** `ThumbnailCache` acepta `max_bytes` (32 MiB por
  defecto, `DEFAULT_MAX_BYTES`; `0` lo desactiva). Lleva la cuenta de bytes en disco y,
  al escribir o al arrancar, expulsa del LRU hasta caber en el presupuesto. Una entrada
  mayor que el tope se conserva sola en vez de vaciar el caché entero.

---

## P4 — Proceso y herramientas

### 1. La rama `feature/ui-typing-and-wiring` sigue existiendo

Se mantuvo a propósito como punto de vuelta atrás. Cuando ya no haga falta:

```bash
git branch -d feature/ui-typing-and-wiring
git push origin --delete feature/ui-typing-and-wiring
```

- **✅ Arreglado (2026-11-14):** borradas `feature/ui-typing-and-wiring` y
  `fix/p1-hardening` en local y en remoto. Solo queda `main`.

### 2. El workflow de release no se ha probado de punta a punta tras el tipado

El release `v1.3.0` salió antes del PR #35. Conviene publicar la siguiente versión
(p. ej. `v1.4.0`) y comprobar que `release.yml` construye el ejecutable con el nuevo
`pyproject.toml` (sin el override de mypy) y con Pillow 12.

- **✅ Arreglado (2026-11-14):** `v1.4.0` publicado desde `main` con el `pyproject.toml`
  ya tipado y `Pillow>=10,<13`. El workflow `Release` tardó 2m36s y adjuntó
  `YouMuDow-v1.4.0-linux.zip`, `-darwin.zip`, `-windows.zip` y `SHA256SUMS`.

### 3. Falta un paso de "entorno limpio" documentado

`docs/contributing.md` debería indicar crear un venv e instalar
`pip install -e ".[dev]"` para que local case con CI (ver P1.3).
- **✅ Arreglado (2026-11-14):** `docs/contributing.md` ya documenta
  `python -m venv .venv` + `pip install -e ".[dev]"`; además el venv local existe con
  Pillow 12.3.0, igual que el CI.

---

## Apéndice — Cómo reproducir las comprobaciones

```bash
# Suite + cobertura
PYTHONPATH=src python3 -m pytest --cov=youmudow --cov-report=term-missing

# Tipos (estricto en toda la UI)
PYTHONPATH=src python3 -m mypy

# Lint y formato
ruff check src/ tests/
ruff format --check src/ tests/

# Arranque real (necesita X)
PYTHONPATH=src python3 scripts/smoke_boot.py
```
