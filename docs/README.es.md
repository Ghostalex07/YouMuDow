# YouMuDow — guía rápida en español

Descargador de audio y vídeo con interfaz de escritorio (Tkinter) y CLI, sobre
`yt-dlp`. La app completa está traducida al español: si tu sistema está en
español, arranca así sola, y puedes cambiarlo en **Ver → Idioma**.

## Instalar

Tienes varias formas; elige la que encaje con cómo te gusta instalar cosas.

**Binario** (lo más rápido): descarga el zip de la última release para tu
sistema, descomprímelo y ejecuta `YouMuDow`. Necesita `ffmpeg` en el PATH.

**pipx** (aislado y fácil de desinstalar):

```bash
pipx install "git+https://github.com/Ghostalex07/YouMuDow.git"
youmudow                  # interfaz gráfica
youmudow-cli --help       # línea de comandos
pipx uninstall youmudow   # para quitarlo
```

**uv**:

```bash
uv tool install "git+https://github.com/Ghostalex07/YouMuDow.git"
youmudow
```

**pip** (en el entorno activo):

```bash
pip install "git+https://github.com/Ghostalex07/YouMuDow.git"
```

YouMuDow no está publicado en PyPI, así que se instala desde el repositorio como
se muestra arriba.

Las tres instalaciones por Python necesitan Python 3.10+, tkinter y `ffmpeg`
(`sudo apt install python3-tk ffmpeg` en Debian/Ubuntu,
`sudo dnf install python3-tkinter ffmpeg` en Fedora).

**Desde el código** (desarrollo):

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/youmudow          # interfaz gráfica
.venv/bin/youmudow-cli --help
```

## Lo básico

1. Escribe un nombre y pulsa Enter, o pega un enlace. También puedes **arrastrar
   un enlace** del navegador sobre la ventana.
2. Elige formato y calidad, o un preset (**Music 320**, **Video 1080**,
   **Archive FLAC**). El panel de detalle enseña duración y tamaño estimado.
3. **Download Now** descarga al momento; **Add to queue** lo deja en cola.
4. **F1** abre la guía dentro de la app.

## Playlists y canales

Pega una playlist, un `@handle` o una URL de canal (con o sin `/videos`,
`/shorts`, `/streams`). Carga la primera página y **Load more** añade la
siguiente. **Add All** encola todo lo cargado; **Add New** solo lo que no está
en tu biblioteca.

## Cola

Pausa y reanudación, reordenar arrastrando filas, `Delete` para quitar la
seleccionada y `Ctrl+Shift+S` para arrancar. Las descargas fallidas se
reintentan solas y se agrupan por causa, con **Retry failed** para relanzarlas
todas. Si cierras la app, la cola se recupera al volver.

## Biblioteca

Pestaña **Library**: total descargado, reparto por formato, canal y mes,
buscador por título/canal/ruta, comprobación de ficheros perdidos,
**Scan folder** e **Import files** para adoptar descargas antiguas, y
**Find duplicates** (mismo tamaño y duración, conserva la copia más reciente).

## Bandeja y apagado

**View → Keep Running in Tray** deja la cola viva al cerrar la ventana (en Linux
necesita un host de notificaciones). **Queue → Shut down when finished** apaga
el equipo 60 s después de terminar la cola; `Escape` lo cancela y no apaga si
algo falló.

## Servidor sin ventana

```bash
youmudow-cli serve --port 8765 --token SECRETO --output ~/Música
curl -H "Authorization: Bearer SECRETO" \
     -d '{"url":"https://youtu.be/xxxx","format":"mp3"}' \
     http://127.0.0.1:8765/api/downloads
```

Rutas: `POST /api/downloads`, `POST /api/downloads/batch`, `GET /api/downloads`,
`POST /api/queue/pause|resume`, `DELETE /api/queue/{id}`, `GET /api/health` y
`GET /api/events` (SSE). Siempre exige token: pásalo con `--token` o deja que
genere uno y lo imprima al arrancar. Escucha solo en localhost por defecto.

## La terminal

```bash
youmudow-cli download --from-file canciones.txt --format mp3 --polite --json
youmudow-cli download "URL" --preset music-320 --subtitles es,en
youmudow-cli download "URL" --dry-run          # enseña el plan, sin red
youmudow-cli history --search "benito" --csv historial.csv
youmudow-cli queue add URL...                  # encola desde un script
youmudow-cli library scan ~/Music --import     # añade lo que falte
youmudow-cli library stats                     # formatos, canales y meses
youmudow-cli library duplicates --delete       # borra copias repetidas
youmudow-cli settings --set max_retries=3
youmudow-cli settings get output_path
youmudow-cli settings list
youmudow-cli doctor --output informe.txt
youmudow-cli completion bash                   # autocompletado
```

`--from-file` acepta una URL por línea o un CSV, salta lo que ya está en la
biblioteca y `--json` devuelve `requested/downloaded/skipped/failed`.
Las opciones de descarga incluyen presets, subtítulos, proxy, concurrencia,
reintentos y apagado al terminar; `--config` permite usar otro fichero de
ajustes.

## Ficheros

| Qué | Linux | Windows |
|-----|-------|---------|
| Ajustes | `~/.config/youmudow/config.json` | `%APPDATA%\\YouMuDow\\config.json` |
| Biblioteca | `~/.config/youmudow/youmudow.db` | `%APPDATA%\\YouMuDow\\youmudow.db` |
| Registro | `~/.config/youmudow/youmudow.log` | `%APPDATA%\\YouMuDow\\youmudow.log` |

**Modo portable**: con `YMD_PORTABLE=1` o un fichero `youmudow.portable` junto
al ejecutable, todo (ajustes, base de datos, caché y registro) se guarda en
`data/` al lado del binario.

## Si algo va mal

- **Ayuda → Export Diagnostics...** genera un informe con versión, ffmpeg,
  entorno y configuración redactada. Es lo primero que conviene mirar.
- Si YouTube pide iniciar sesión, configura cookies en las opciones o usa
  `--cookies cookies.txt` en la CLI.
- Los binarios no están firmados: Windows muestra un aviso la primera vez.

## Contribuidores

YouMuDow está creado y mantenido por [Ghostalex07](https://github.com/Ghostalex07).
