from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import asdict, dataclass, field
from json import JSONDecodeError
from pathlib import Path
from typing import Any, Iterable

from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn, TimeElapsedColumn

from .config import GhbbError, get_db_path, resolve_backup_root
from .db import connect_db, ensure_schema, utc_now
from .normalizers import (
    NormalizationError,
    NormalizedAttachment,
    NormalizedItem,
    NormalizedLabel,
    NormalizedRepo,
    discover_repo_from_item,
    normalize_attachment_manifest,
    normalize_item,
    normalize_label,
    repo_from_label,
)
from .search import database_stats, rebuild_fts, clear_fts

KIND_DIRS = {
    "issue": "issues",
    "pull": "pulls",
    "discussion": "discussions",
    "release": "releases",
}


@dataclass(slots=True)
class ImportSummary:
    backup_root: str
    db_path: str
    repositories: int = 0
    items: dict[str, int] = field(default_factory=dict)
    comments: dict[str, int] = field(default_factory=dict)
    labels: int = 0
    attachments: int = 0
    release_assets: int = 0
    fts_docs: int = 0
    warnings: int = 0
    skipped_malformed_files: int = 0
    skipped_attachment_manifests: int = 0
    skipped_attachment_rows: int = 0
    started_at: str = ""
    finished_at: str = ""
    elapsed_seconds: float = 0.0
    warning_messages: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ImportWarnings:
    def __init__(self) -> None:
        self.messages: list[str] = []
        self.count = 0
        self.skipped_malformed_files = 0
        self.skipped_attachment_manifests = 0
        self.skipped_attachment_rows = 0

    def warn(self, message: str) -> None:
        self.count += 1
        if len(self.messages) < 50:
            self.messages.append(message)

    def malformed(self, path: Path, message: str) -> None:
        self.skipped_malformed_files += 1
        self.warn(f"Skipping malformed {path}: {message}")

    def attachment_manifest(self, path: Path, message: str, rows: int = 0) -> None:
        self.skipped_attachment_manifests += 1
        self.skipped_attachment_rows += rows
        self.warn(f"Skipping attachment manifest {path}: {message}")


def load_json(path: Path, warnings: ImportWarnings) -> Any | None:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except JSONDecodeError as exc:
        warnings.malformed(path, str(exc))
    except OSError as exc:
        warnings.malformed(path, str(exc))
    return None


def _item_files(repo_dir: Path, kind: str) -> list[Path]:
    folder = repo_dir / KIND_DIRS[kind]
    if not folder.is_dir():
        return []
    if kind == "release":
        return sorted(path for path in folder.glob("*.json") if path.is_file())
    return sorted((path for path in folder.glob("*.json") if path.is_file() and path.stem.isdigit()), key=lambda p: int(p.stem))


def _attachment_manifest_files(repo_dir: Path) -> list[Path]:
    manifests: list[Path] = []
    for folder in ("issues", "pulls", "discussions"):
        base = repo_dir / folder / "attachments"
        if base.is_dir():
            manifests.extend(path for path in base.glob("*/manifest.json") if path.is_file())
    return sorted(manifests)


def _relative_path(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def discover_repo(repo_dir: Path, warnings: ImportWarnings) -> NormalizedRepo:
    labels_path = repo_dir / "labels" / "labels.json"
    if labels_path.is_file():
        data = load_json(labels_path, warnings)
        if isinstance(data, list):
            for label in data:
                if isinstance(label, dict):
                    repo = repo_from_label(label)
                    if repo:
                        return repo

    for kind in ("issue", "pull", "discussion", "release"):
        for path in _item_files(repo_dir, kind):
            data = load_json(path, warnings)
            if isinstance(data, dict):
                repo = discover_repo_from_item(kind, data)
                if repo:
                    return repo

    raise GhbbError(
        f"Could not derive repository owner/name for {repo_dir}. "
        "Expected URLs inside labels, issues, pulls, discussions, or releases."
    )


def clear_imported_tables(conn: sqlite3.Connection) -> None:
    clear_fts(conn)
    conn.execute("DELETE FROM attachments")
    conn.execute("DELETE FROM release_assets")
    conn.execute("DELETE FROM item_labels")
    conn.execute("DELETE FROM comments")
    conn.execute("DELETE FROM items")
    conn.execute("DELETE FROM labels")
    conn.execute("DELETE FROM repositories")


def _insert_repository(conn: sqlite3.Connection, repo: NormalizedRepo, repo_dir: Path, backup_root: Path, run_id: int) -> int:
    now = utc_now()
    source_dir = _relative_path(repo_dir, backup_root)
    conn.execute(
        """
        INSERT INTO repositories(owner, name, full_name, source_dir, first_seen_at, last_import_run_id)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(owner, name) DO UPDATE SET
            full_name = excluded.full_name,
            source_dir = excluded.source_dir,
            last_import_run_id = excluded.last_import_run_id
        """,
        (repo.owner, repo.name, repo.full_name, source_dir, now, run_id),
    )
    row = conn.execute("SELECT id FROM repositories WHERE owner = ? AND name = ?", (repo.owner, repo.name)).fetchone()
    if row is None:
        raise GhbbError(f"Failed to insert repository {repo.full_name}")
    return int(row["id"])


def _insert_label(conn: sqlite3.Connection, repo_id: int, label: NormalizedLabel) -> None:
    conn.execute(
        """
        INSERT INTO labels(repo_id, name, color, description, is_default, url)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(repo_id, name) DO UPDATE SET
            color = COALESCE(excluded.color, labels.color),
            description = COALESCE(excluded.description, labels.description),
            is_default = COALESCE(excluded.is_default, labels.is_default),
            url = COALESCE(excluded.url, labels.url)
        """,
        (
            repo_id,
            label.name,
            label.color,
            label.description,
            int(label.is_default) if label.is_default is not None else None,
            label.url,
        ),
    )


def _ensure_item_label(conn: sqlite3.Connection, repo_id: int, item_id: int, label_name: str) -> None:
    conn.execute("INSERT OR IGNORE INTO labels(repo_id, name) VALUES (?, ?)", (repo_id, label_name))
    conn.execute("INSERT OR IGNORE INTO item_labels(item_id, label_name) VALUES (?, ?)", (item_id, label_name))


def _insert_item(conn: sqlite3.Connection, repo_id: int, item: NormalizedItem, run_id: int, imported_at: str) -> int:
    cur = conn.execute(
        """
        INSERT INTO items(
            repo_id, kind, item_key, number, tag_name, title, body, body_text,
            state, state_reason, author, author_association, created_at, updated_at,
            closed_at, published_at, url, comments_count, reactions_count,
            merged_at, is_draft, base_ref, head_ref, merge_commit_sha,
            is_prerelease, is_draft_release, target_commitish,
            source_path, source_mtime, source_size, imported_at, import_run_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            repo_id,
            item.kind,
            item.item_key,
            item.number,
            item.tag_name,
            item.title,
            item.body,
            item.body_text,
            item.state,
            item.state_reason,
            item.author,
            item.author_association,
            item.created_at,
            item.updated_at,
            item.closed_at,
            item.published_at,
            item.url,
            item.comments_count,
            item.reactions_count,
            item.merged_at,
            int(item.is_draft) if item.is_draft is not None else None,
            item.base_ref,
            item.head_ref,
            item.merge_commit_sha,
            int(item.is_prerelease) if item.is_prerelease is not None else None,
            int(item.is_draft_release) if item.is_draft_release is not None else None,
            item.target_commitish,
            item.source_path,
            item.source_mtime,
            item.source_size,
            imported_at,
            run_id,
        ),
    )
    item_id = int(cur.lastrowid)

    for label in item.labels:
        _ensure_item_label(conn, repo_id, item_id, label)

    for comment in item.comments:
        conn.execute(
            """
            INSERT OR IGNORE INTO comments(
                item_id, kind, external_id, parent_external_id, sequence, author,
                author_association, body, body_text, state, path, diff_hunk,
                commit_id, created_at, updated_at, submitted_at, published_at,
                url, reactions_count
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_id,
                comment.kind,
                comment.external_id,
                comment.parent_external_id,
                comment.sequence,
                comment.author,
                comment.author_association,
                comment.body,
                comment.body_text,
                comment.state,
                comment.path,
                comment.diff_hunk,
                comment.commit_id,
                comment.created_at,
                comment.updated_at,
                comment.submitted_at,
                comment.published_at,
                comment.url,
                comment.reactions_count,
            ),
        )

    for asset in item.release_assets:
        conn.execute(
            """
            INSERT OR IGNORE INTO release_assets(
                item_id, name, label, content_type, size_bytes, download_count,
                state, browser_download_url, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_id,
                asset.name,
                asset.label,
                asset.content_type,
                asset.size_bytes,
                asset.download_count,
                asset.state,
                asset.browser_download_url,
                asset.created_at,
                asset.updated_at,
            ),
        )

    return item_id


def _insert_attachment(conn: sqlite3.Connection, item_id: int, attachment: NormalizedAttachment) -> None:
    conn.execute(
        """
        INSERT INTO attachments(
            item_id, manifest_path, local_path, original_url, original_filename,
            saved_as, content_type, size_bytes, success, http_status,
            downloaded_at, error
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            item_id,
            attachment.manifest_path,
            attachment.local_path,
            attachment.original_url,
            attachment.original_filename,
            attachment.saved_as,
            attachment.content_type,
            attachment.size_bytes,
            int(attachment.success) if attachment.success is not None else None,
            attachment.http_status,
            attachment.downloaded_at,
            attachment.error,
        ),
    )


def _progress_context(quiet: bool) -> Progress | None:
    if quiet:
        return None
    return Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=Console(stderr=True),
    )


def _iter_progress(progress: Progress | None, description: str, paths: list[Path]) -> Iterable[Path]:
    if progress is None:
        yield from paths
        return
    task_id = progress.add_task(description, total=len(paths))
    try:
        for path in paths:
            yield path
            progress.advance(task_id)
    finally:
        progress.remove_task(task_id)


def run_import(backup_root_arg: str | Path | None = None, *, quiet: bool = False) -> ImportSummary:
    backup_root = resolve_backup_root(backup_root_arg)
    db_path = get_db_path()
    started_clock = time.perf_counter()
    warnings = ImportWarnings()
    started_at = utc_now()

    conn = connect_db(db_path, create=True)
    try:
        ensure_schema(conn)
        conn.commit()
        run_id = conn.execute(
            "INSERT INTO import_runs(backup_root, started_at, status) VALUES (?, ?, 'running')",
            (str(backup_root), started_at),
        ).lastrowid
        conn.commit()

        repo_dirs = sorted(path for path in (backup_root / "repositories").iterdir() if path.is_dir())
        item_id_cache: dict[tuple[int, str, str], int] = {}
        progress = _progress_context(quiet)
        if progress is None:
            progress_manager = None
        else:
            progress_manager = progress

        try:
            if progress_manager is not None:
                progress_manager.__enter__()
            with conn:
                clear_imported_tables(conn)
                imported_at = utc_now()
                for repo_dir in repo_dirs:
                    repo = discover_repo(repo_dir, warnings)
                    repo_id = _insert_repository(conn, repo, repo_dir, backup_root, int(run_id))

                    labels_path = repo_dir / "labels" / "labels.json"
                    if labels_path.is_file():
                        data = load_json(labels_path, warnings)
                        if isinstance(data, list):
                            for raw_label in data:
                                if not isinstance(raw_label, dict):
                                    continue
                                label = normalize_label(raw_label)
                                if label:
                                    _insert_label(conn, repo_id, label)
                        elif data is not None:
                            warnings.malformed(labels_path, "Expected a JSON list of labels")

                    for kind in ("issue", "pull", "discussion", "release"):
                        files = _item_files(repo_dir, kind)
                        for path in _iter_progress(progress, f"{repo.name} {KIND_DIRS[kind]}", files):
                            data = load_json(path, warnings)
                            if not isinstance(data, dict):
                                if data is not None:
                                    warnings.malformed(path, "Expected a JSON object")
                                continue
                            try:
                                item = normalize_item(kind, data, path, backup_root)
                            except NormalizationError as exc:
                                warnings.malformed(path, str(exc))
                                continue
                            if item.repo and (item.repo.owner != repo.owner or item.repo.name != repo.name):
                                warnings.warn(
                                    f"{path} identifies repo {item.repo.full_name}; importing under {repo.full_name} from directory"
                                )
                            item_id = _insert_item(conn, repo_id, item, int(run_id), imported_at)
                            item_id_cache[(repo_id, item.kind, item.item_key)] = item_id

                    manifests = _attachment_manifest_files(repo_dir)
                    for path in _iter_progress(progress, f"{repo.name} attachments", manifests):
                        data = load_json(path, warnings)
                        if not isinstance(data, dict):
                            warnings.attachment_manifest(path, "Expected a JSON object")
                            continue
                        try:
                            manifest = normalize_attachment_manifest(data, path, backup_root)
                        except NormalizationError as exc:
                            warnings.attachment_manifest(path, str(exc))
                            continue
                        item_id = item_id_cache.get((repo_id, manifest.item_kind, manifest.item_key))
                        if item_id is None:
                            rows = len(manifest.attachments)
                            warnings.attachment_manifest(
                                path,
                                f"Parent {manifest.item_kind} {manifest.item_key} was not imported",
                                rows=rows,
                            )
                            continue
                        for attachment in manifest.attachments:
                            _insert_attachment(conn, item_id, attachment)

                fts_docs = rebuild_fts(conn)
                finished_at = utc_now()
                conn.execute(
                    "UPDATE import_runs SET finished_at = ?, status = 'ok', error = NULL WHERE id = ?",
                    (finished_at, run_id),
                )
        except Exception as exc:
            if progress_manager is not None:
                progress_manager.__exit__(type(exc), exc, exc.__traceback__)
            raise
        else:
            if progress_manager is not None:
                progress_manager.__exit__(None, None, None)
    except Exception as exc:
        try:
            with conn:
                conn.execute(
                    "UPDATE import_runs SET finished_at = ?, status = 'failed', error = ? WHERE id = ?",
                    (utc_now(), str(exc), run_id if 'run_id' in locals() else None),
                )
        except Exception:
            pass
        raise

    stats = database_stats(conn, str(db_path))
    elapsed = time.perf_counter() - started_clock
    summary = ImportSummary(
        backup_root=str(backup_root),
        db_path=str(db_path),
        repositories=stats["totals"]["repositories"],
        items=stats["item_counts"],
        comments=stats["comment_counts"],
        labels=stats["totals"]["labels"],
        attachments=stats["totals"]["attachments"],
        release_assets=stats["totals"]["release_assets"],
        fts_docs=stats["totals"]["fts_docs"],
        warnings=warnings.count,
        skipped_malformed_files=warnings.skipped_malformed_files,
        skipped_attachment_manifests=warnings.skipped_attachment_manifests,
        skipped_attachment_rows=warnings.skipped_attachment_rows,
        started_at=started_at,
        finished_at=stats["last_import"]["finished_at"] if stats["last_import"] else utc_now(),
        elapsed_seconds=round(elapsed, 3),
        warning_messages=warnings.messages,
    )
    conn.close()
    return summary
