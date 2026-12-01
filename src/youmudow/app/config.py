import copy
import json
import logging
from pathlib import Path
from typing import Any

from youmudow.app.settings import DEFAULT_SETTINGS, coerce_setting, normalize_settings
from youmudow.domain.models import DownloadOptions
from youmudow.paths import config_dir
from youmudow.services.persistence import backup_corrupt, write_atomic

logger = logging.getLogger(__name__)


CONFIG_DIR: Path = config_dir()
CONFIG_FILE: Path = CONFIG_DIR / "config.json"


DEFAULT_CONFIG: dict[str, Any] = dict(DEFAULT_SETTINGS)


class AppConfig:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._data: dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)
        self._load()

    def _config_file(self) -> Path:
        return self._path if self._path is not None else CONFIG_FILE

    def _load(self) -> None:
        try:
            if self._config_file().exists():
                with open(self._config_file(), encoding="utf-8") as f:
                    stored = json.load(f)
                if not isinstance(stored, dict):
                    raise ValueError(f"expected a JSON object, got {type(stored).__name__}")
                self._data = normalize_settings(stored)
        except ValueError as e:
            backup = backup_corrupt(self._config_file())
            logger.warning(
                "Corrupted config file (%s), using defaults. Original kept at %s",
                e,
                backup,
            )
        except OSError as e:
            logger.warning("Failed to load config: %s", e)

    def save(self) -> None:
        try:
            self._config_file().parent.mkdir(parents=True, exist_ok=True)
            write_atomic(self._config_file(), json.dumps(self._data, indent=2))
        except OSError as e:
            logger.warning("Failed to save config: %s", e)

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def get_str(self, key: str, default: str = "") -> str:
        value = self._data.get(key, default)
        return default if value is None else str(value)

    def set(self, key: str, value: Any) -> None:
        self._data[key] = coerce_setting(key, value)

    def snapshot(self) -> dict[str, Any]:
        """A copy of every stored setting, safe to hand to other services."""
        return copy.deepcopy(self._data)

    @property
    def window_geometry(self) -> str:
        return str(self._data.get("window_geometry", ""))

    @window_geometry.setter
    def window_geometry(self, value: str) -> None:
        self._data["window_geometry"] = value

    @property
    def output_path(self) -> Path:
        return Path(str(self._data.get("output_path", DEFAULT_CONFIG["output_path"])))

    @output_path.setter
    def output_path(self, value: Path | str) -> None:
        self._data["output_path"] = str(value)

    @property
    def playlist_limit(self) -> int:
        """How many entries a playlist or channel search may load, clamped to 1..500."""
        try:
            return max(1, min(500, int(self._data.get("playlist_limit", 50))))
        except (TypeError, ValueError):
            return 50

    @playlist_limit.setter
    def playlist_limit(self, value: int) -> None:
        try:
            self._data["playlist_limit"] = max(1, min(500, int(value)))
        except (TypeError, ValueError):
            self._data["playlist_limit"] = 50

    def add_search(self, query: str) -> None:
        history = self.get("search_history", [])
        if query in history:
            history.remove(query)
        history.insert(0, query)
        self.set("search_history", history[:10])

    def get_search_history(self) -> list[str]:
        history = self.get("search_history", [])
        return [str(item) for item in history] if isinstance(history, list) else []

    def to_download_options(self) -> DownloadOptions:
        return DownloadOptions(
            file_format=str(self._data.get("format", "mp3")),
            quality=str(self._data.get("quality", "best")),
            subtitles=bool(self._data.get("subtitles", False)),
            subtitle_lang=str(self._data.get("subtitle_lang", "en")),
            embed_subtitles=bool(self._data.get("embed_subtitles", False)),
            use_cookies=bool(self._data.get("use_cookies", False)),
            cookies_file=str(self._data.get("cookies_file", ""))
            if self._data.get("cookies_source") == "file"
            else None,
            cookies_from_browser=str(self._data.get("browser", "chrome"))
            if self._data.get("cookies_source") != "file"
            else None,
            cookies_profile=str(self._data.get("profile", "")) or None,
            rate_limit=str(self._data.get("rate_limit", "")) or None,
            split_chapters=bool(self._data.get("split_chapters", False)),
        )

    def from_download_options(self, opts: DownloadOptions) -> None:
        self._data["format"] = opts.file_format or "mp3"
        self._data["quality"] = opts.quality or "best"
        self._data["subtitles"] = opts.subtitles
        self._data["subtitle_lang"] = opts.subtitle_lang or "en"
        self._data["embed_subtitles"] = opts.embed_subtitles
        self._data["use_cookies"] = opts.use_cookies
        self._data["cookies_source"] = "file" if opts.cookies_file else "browser"
        self._data["cookies_file"] = opts.cookies_file or ""
        self._data["browser"] = opts.cookies_from_browser or "chrome"
        self._data["profile"] = opts.cookies_profile or "Default"
        self._data["rate_limit"] = opts.rate_limit or ""
        self._data["split_chapters"] = opts.split_chapters
