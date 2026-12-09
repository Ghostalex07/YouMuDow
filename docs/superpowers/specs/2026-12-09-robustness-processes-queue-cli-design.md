# Robustez de subprocesos, cola y CLI — diseño

Fecha: 2026-12-09
Estado: aprobado

## Intención

Cerrar los cuatro fallos que quedaron anotados tras las auditorías de 1.31.3:
procesos hijos que sobreviven al cierre, una búsqueda de playlist que no se
puede cancelar, dos escritores de cola que pueden pisarse y el flag
`_is_downloading` que puede quedarse atascado. De paso, arreglar las
inexactitudes del `--help` del CLI.

El objetivo no es reescribir nada: el núcleo de descarga y el
comportamiento de la ventana se quedan como están. Cada pieza es un cambio
local con un test que falla antes y pasa después.

## Objetivos

- Ningún `pip`, `yt-dlp` ni ffmpeg sobrevive a que el usuario cierre YouMuDow.
- Cancelar una búsqueda de playlist detiene el proceso y descarta lo que
  llegue tarde.
- La cola persistida refleja siempre el último estado, sin escrituras que se
  pisen.
- Los botones de descarga no pueden quedarse deshabilitados por un clic que no
  arrancó nada.
- `--help` dice la verdad: token, `queue run`, flags globales y errores de
  rango.

## No objetivos

- Matar procesos de terceros que no lancemos nosotros.
- Cambiar la UI o el formato de la cola persistida.
- Añadir cancelación a la descarga normal: ya existe y funciona.
- Reescribir el parser del CLI.

## Restricciones

- Windows no tiene grupos de proceso ni `killpg`: allí se mata el hijo directo.
- Los hilos de la UI no pueden tocar Tk; los resultados se entregan por
  `_schedule`.
- El venv de desarrollo es `.venv` (Python 3.12); la suite debe seguir verde en
  3.10/3.11 y en Windows.

## Alternativas consideradas

### Subprocesos

- **Registro central + `run_capture` propio (elegida).** Un helper único lanza
  con `start_new_session=True`, apunta el `Popen` en un registro con lock y
  ofrece `shutdown_all()`. Sirve tanto para el cierre como para cancelar una
  operación concreta, y es el mismo patrón que ya usa la descarga.
- **Que cada servicio mate su grupo.** Duplica lógica en tres módulos y no
  resuelve la cancelación de la playlist.
- **`PR_SET_PDEATHSIG` / Job Objects.** Solo Linux/Windows respectivamente,
  más código de plataforma para el mismo resultado.

### Cancelación de playlist

- **Token que baja hasta el proceso (elegida).** `threading.Event` desde la
  ventana hasta `run_capture`; el proceso se termina en el acto y un número de
  generación descarta resultados tardíos.
- **Solo descartar resultados.** Barato, pero yt-dlp sigue descargando la lista
  entera y puede encadenar más peticiones.

### Escritura de la cola

- **Lock que cubre snapshot y escritura (elegida).** Dos líneas; elimina la
  carrera entre el hilo `queue-writer` y un `flush_queue()` desde otro hilo.
- **Un único escritor obligatorio.** Habría que encolar los flushes y esperar,
  más maquinaria para el mismo resultado.

### `_is_downloading`

- **Propiedad derivada de `StateManager.state` (elegida).** Desaparece el
  estado duplicado; no puede desincronizarse.
- **Resetear el flag si no arrancó nada.** Arregla el síntoma, deja dos
  fuentes de verdad.

### CLI

- **Arreglos puntuales (elegida).** Textos, ejemplos y validación; el parser ya
  está bien estructurado.
- **Reescribir con grupos.** Coste alto, ganancia estética.

## Diseño

### 1. `run_capture` con registro y cancelación

En `adapters/ytdlp_process.py`:

- `run_capture(args, timeout, cancel_event=None)` deja de delegar en
  `subprocess.run`. Lanza con `Popen(stdout=PIPE, stderr=PIPE,
  start_new_session=True)`, registra el proceso y hace polling cada 50 ms
  comprobando `cancel_event` y el plazo.
- Al cancelar o expirar: `terminate_process_group` y devolver un
  `CompletedProcess` con `returncode` negativo (`CANCELLED_RETURNCODE = -3`,
  `TIMEOUT_RETURNCODE = -2` ya existe para descargas).
- `shutdown_all(timeout=2.0)` termina todos los procesos registrados; lo llama
  el cierre de la app y el CLI al salir.
- El registro es un `set[Popen]` con lock; el proceso se quita en `finally`.
- Sin `cancel_event`, el comportamiento es el de antes (bloquea hasta terminar
  o expirar), así que búsqueda, metadata y formatos no cambian.

### 2. Servicios de entorno y actualización

`environment_service` y `updater_service` pasan a usar `run_capture` (con
timeout amplio) en lugar de `subprocess.run`, de modo que `pip` queda
registrado y muere en `shutdown_all()`. No cambian sus callbacks ni sus hilos.

Enganche del cierre: `MainWindow._on_close` (o el controlador, donde ya se
para la descarga) llama a `shutdown_all()` después de `download_service.stop()`;
el CLI lo llama en el `finally` de `main()`.

### 3. Cancelar la búsqueda de playlist

- `YtdlpAdapter.get_playlist_videos(url, limit, start, cancel_event=None)` y
  `SearchService.get_playlist(..., cancel_event=None)` propagan el evento.
- `Controller.cancel_search()` guarda un `threading.Event` en
  `self._search_cancel` (creado al empezar cada búsqueda) y lo activa.
- `WindowSearch` guarda una generación por petición; `done()` solo pinta si la
  generación sigue siendo la actual, y `cancel()` incrementa la generación.
- El barrido de miniaturas del resultado tampoco debe seguir: se comprueba el
  evento antes de cada miniatura.

### 4. Cola: escritura atómica

`_flush_queue` toma un `_write_lock` nuevo que cubre snapshot y escritura; el
`_persist_lock` se queda solo para el flag `_persist_dirty`. `flush_queue()`
desde el cierre sigue funcionando y ya no puede pisar al writer.

### 5. `_is_downloading` derivado

`MainWindow._is_downloading` pasa a ser una propiedad de solo lectura:
`self._controller.state.state is AppState.DOWNLOADING`. Se eliminan las
asignaciones en `window.py` y `window_state.py`. `_on_start_queue` deja de
necesitar el guardia (arrancar dos veces ya es idempotente en el servicio).

Riesgo: entre el clic y el primer snapshot el botón puede quedar activo un
instante; el servicio ignora la segunda llamada, así que no hay doble descarga.

### 6. CLI

- `--token`: «si lo omites se genera uno y se imprime al arrancar».
- `queue`: describir `run` y `add`, y corregir el texto de `urls`.
- Flags globales repetidos: `help=argparse.SUPPRESS` en las copias de los
  subcomandos (siguen funcionando, no ensucian la ayuda).
- `--retries`: tipo que valida 0..5 con mensaje claro en vez de recortar.
- `epilog` con 2-3 ejemplos en la raíz y en `download`, `serve` y `library`.

## Lo que queda al implementador

- Nombres exactos y colocación de los tests.
- Si `shutdown_all()` necesita un `atexit` de respaldo además del cierre
  explícito (probablemente sí, para el CLI cuando muere por excepción).
- Ajustar los tests de UI existentes que asignan `_is_downloading` en mocks.
