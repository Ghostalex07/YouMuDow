"""Find media files in the output folder that the library does not know about."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

MEDIA_EXTENSIONS = frozenset(
    {
        ".aac",
        ".flac",
        ".m4a",
        ".mkv",
        ".mp3",
        ".mp4",
        ".ogg",
        ".opus",
        ".wav",
        ".webm",
    }
)


@dataclass(frozen=True)
class ScannedFile:
    """One media file found on disk."""

    path: Path
    size: int


def media_files(folder: Path, extensions: Iterable[str] = MEDIA_EXTENSIONS) -> list[ScannedFile]:
    """Media files under ``folder``, newest first. Missing folders yield ``[]``."""
    wanted = {ext.lower() for ext in extensions}
    if not folder.is_dir():
        return []
    found: list[tuple[float, ScannedFile]] = []
    for path in folder.rglob("*"):
        if path.suffix.lower() not in wanted or not path.is_file():
            continue
        try:
            info = path.stat()
        except OSError:
            # The file was removed (or became unreadable) between the directory
            # listing and this stat: skip it instead of failing the whole scan.
            continue
        found.append((info.st_mtime, ScannedFile(path=path, size=info.st_size)))
    found.sort(key=lambda item: item[0], reverse=True)
    return [item for _, item in found]


def find_orphans(files: Iterable[ScannedFile], known_paths: Iterable[str]) -> list[ScannedFile]:
    """Files whose resolved path is not recorded in the library."""
    known = {str(Path(path).resolve()) for path in known_paths}
    return [item for item in files if str(item.path.resolve()) not in known]
