from __future__ import annotations

import os
from pathlib import Path


class GhbbError(RuntimeError):
    """User-facing error with an actionable message."""


def get_db_path() -> Path:
    """Resolve the ghbb database path from GHBB_DB or ./ghbb.db."""

    env_value = os.environ.get("GHBB_DB")
    if env_value and env_value.strip():
        return Path(env_value).expanduser().resolve()
    return (Path.cwd() / "ghbb.db").resolve()


def resolve_backup_root(backup_root: str | Path | None = None) -> Path:
    """Resolve and validate a python-github-backup root directory."""

    if backup_root is not None:
        root = Path(backup_root).expanduser().resolve()
        if not (root / "repositories").is_dir():
            raise GhbbError(f"Backup root does not contain a repositories/ directory: {root}")
        return root

    cwd = Path.cwd()
    candidates = [cwd / "backup", cwd]
    for candidate in candidates:
        if (candidate / "repositories").is_dir():
            return candidate.resolve()

    raise GhbbError(
        "Could not find a backup root. Pass BACKUP_ROOT, or run from a directory "
        "containing backup/repositories or repositories."
    )
