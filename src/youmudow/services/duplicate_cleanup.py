"""Safe deletion of duplicate download copies.

Shared by the GUI controller, the CLI and the HTTP server so every path
applies the same rules: never unlink the file the kept entry still points to,
only delete copies whose bytes really match the kept file, leave the extras
alone when the kept copy is gone, and optionally confine deletions to a root
folder (used by the server).
"""

import hashlib
import logging
import os
from collections.abc import Callable, Iterable
from pathlib import Path

from youmudow.domain.duplicates import DuplicateGroup
from youmudow.services.library_store import LibraryStore

logger = logging.getLogger(__name__)

_CHUNK_SIZE = 1 << 20


def _content_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _same_file(left: Path, right: Path) -> bool:
    try:
        if left.resolve() == right.resolve():
            return True
        return os.path.samefile(left, right)
    except OSError:
        return False


def delete_duplicate_files(
    groups: Iterable[DuplicateGroup],
    store: LibraryStore | None = None,
    *,
    output_root: Path | None = None,
    restrict_to_output_root: bool = False,
    on_warning: Callable[[str], None] | None = None,
) -> tuple[int, int]:
    """Delete the extra copies of duplicate groups; returns (deleted, freed_bytes).

    The kept copy must still exist. An extra that points at the same file as
    the kept copy (same resolved path or ``samefile``: a shared path, symlink
    or hardlink) never causes an unlink: only its surplus history row is
    removed and it adds nothing to the freed space. Before deleting, the two
    files are compared by content hash, because equal size and duration do not
    guarantee identical bytes. With ``restrict_to_output_root``, extras whose
    resolved path is outside ``output_root`` are refused.
    """
    warn = on_warning if on_warning is not None else logger.warning
    deleted = 0
    freed = 0
    for group in groups:
        keep_path = Path(group.keep.output_path)
        if not keep_path.exists():
            warn(f"Not deleting extras for {keep_path}: the kept copy is missing")
            continue
        keep_digest: str | None = None
        digest_attempted = False
        for entry in group.extras:
            extra_path = Path(entry.output_path)
            if restrict_to_output_root:
                target = extra_path.expanduser().resolve()
                if output_root is None or not target.is_relative_to(output_root):
                    warn(f"Refusing to delete {target}: it is outside the output folder")
                    continue
            if _same_file(keep_path, extra_path):
                if store is not None:
                    store.remove_history(entry)
                continue
            if not extra_path.exists():
                if store is not None:
                    store.remove_history(entry)
                continue
            if not digest_attempted:
                digest_attempted = True
                try:
                    keep_digest = _content_digest(keep_path)
                except OSError as exc:
                    warn(f"Not deleting extras for {keep_path}: cannot be read ({exc})")
                    break
            try:
                extra_digest = _content_digest(extra_path)
            except OSError as exc:
                warn(f"Refusing to delete {extra_path}: cannot be read ({exc})")
                continue
            if extra_digest != keep_digest:
                warn(f"Refusing to delete {extra_path}: its content differs from {keep_path}")
                continue
            try:
                extra_path.unlink()
            except OSError as exc:
                warn(f"Could not delete {extra_path}: {exc}")
                continue
            if store is not None:
                store.remove_history(entry)
            deleted += 1
            freed += entry.file_size_bytes
    return deleted, freed
