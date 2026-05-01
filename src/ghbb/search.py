from __future__ import annotations

import shlex
import sqlite3
from typing import Any

from .config import GhbbError

ITEM_KINDS = {"issue", "pull", "discussion", "release"}
KIND_ALIASES = {
    "issues": "issue",
    "issue": "issue",
    "pr": "pull",
    "prs": "pull",
    "pull": "pull",
    "pulls": "pull",
    "pull-request": "pull",
    "pull-requests": "pull",
    "discussion": "discussion",
    "discussions": "discussion",
    "release": "release",
    "releases": "release",
}


def normalize_kind(kind: str | None) -> str | None:
    if kind is None or kind == "":
        return None
    normalized = KIND_ALIASES.get(kind.strip().lower())
    if not normalized:
        raise GhbbError(f"Unsupported kind '{kind}'. Use issue, pull, discussion, or release.")
    return normalized


def clear_fts(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("INSERT INTO search_fts(search_fts) VALUES('delete-all')")
    except sqlite3.OperationalError:
        conn.execute("DELETE FROM search_fts")
    conn.execute("DELETE FROM search_docs")


def rebuild_fts(conn: sqlite3.Connection) -> int:
    """Rebuild search_docs/search_fts from items and comments."""

    clear_fts(conn)
    docs = 0

    item_rows = conn.execute(
        """
        SELECT id, repo_id, kind, title, body, body_text, author, created_at, updated_at, url
        FROM items
        ORDER BY id
        """
    ).fetchall()
    for row in item_rows:
        body = row["body_text"] or row["body"] or ""
        title = row["title"] or ""
        if not title and not body:
            continue
        cur = conn.execute(
            """
            INSERT INTO search_docs(repo_id, item_id, comment_id, doc_type, title, body, author, created_at, updated_at, url)
            VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["repo_id"],
                row["id"],
                "item",
                title,
                body,
                row["author"] or "",
                row["created_at"],
                row["updated_at"],
                row["url"],
            ),
        )
        doc_id = cur.lastrowid
        conn.execute(
            "INSERT INTO search_fts(rowid, title, body, author) VALUES (?, ?, ?, ?)",
            (doc_id, title, body, row["author"] or ""),
        )
        docs += 1

    comment_rows = conn.execute(
        """
        SELECT
            c.id,
            c.item_id,
            c.kind,
            c.body,
            c.body_text,
            c.author,
            c.created_at,
            c.updated_at,
            c.submitted_at,
            c.published_at,
            c.url,
            i.repo_id,
            i.title
        FROM comments c
        JOIN items i ON i.id = c.item_id
        ORDER BY c.id
        """
    ).fetchall()
    for row in comment_rows:
        body = row["body_text"] or row["body"] or ""
        if not body:
            continue
        title = row["title"] or ""
        created_at = row["created_at"] or row["submitted_at"] or row["published_at"]
        cur = conn.execute(
            """
            INSERT INTO search_docs(repo_id, item_id, comment_id, doc_type, title, body, author, created_at, updated_at, url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["repo_id"],
                row["item_id"],
                row["id"],
                row["kind"],
                title,
                body,
                row["author"] or "",
                created_at,
                row["updated_at"],
                row["url"],
            ),
        )
        doc_id = cur.lastrowid
        conn.execute(
            "INSERT INTO search_fts(rowid, title, body, author) VALUES (?, ?, ?, ?)",
            (doc_id, title, body, row["author"] or ""),
        )
        docs += 1

    return docs


def build_fts_query(query: str | list[str] | tuple[str, ...]) -> str:
    if isinstance(query, (list, tuple)):
        text = " ".join(part for part in query if part)
    else:
        text = query
    text = text.strip()
    if not text:
        raise GhbbError("Search query cannot be empty.")
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    if not tokens:
        raise GhbbError("Search query cannot be empty.")
    quoted = []
    for token in tokens:
        escaped = token.replace('"', '""')
        quoted.append(f'"{escaped}"')
    return " ".join(quoted)


def search_documents(
    conn: sqlite3.Connection,
    query: str | list[str] | tuple[str, ...],
    *,
    repo: str | None = None,
    kind: str | None = None,
    state: str | None = None,
    author: str | None = None,
    label: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    if limit < 1:
        raise GhbbError("--limit must be at least 1.")
    if offset < 0:
        raise GhbbError("--offset must be non-negative.")
    normalized_kind = normalize_kind(kind)
    text_query = " ".join(query) if isinstance(query, (list, tuple)) else query
    fts_query = build_fts_query(text_query)

    predicates = ["search_fts MATCH ?"]
    params: list[Any] = [fts_query]
    if repo:
        predicates.append("(r.name = ? OR r.full_name = ?)")
        params.extend([repo, repo])
    if normalized_kind:
        predicates.append("i.kind = ?")
        params.append(normalized_kind)
    if state:
        predicates.append("i.state = ?")
        params.append(state)
    if author:
        predicates.append("(i.author = ? OR sd.author = ?)")
        params.extend([author, author])
    if label:
        predicates.append("EXISTS (SELECT 1 FROM item_labels il WHERE il.item_id = i.id AND il.label_name = ?)")
        params.append(label)

    sql = f"""
        SELECT
            sd.id AS search_doc_id,
            sd.doc_type,
            sd.comment_id,
            r.owner,
            r.name AS repo_name,
            r.full_name,
            i.id AS item_id,
            i.kind,
            i.item_key,
            i.number,
            i.tag_name,
            i.title,
            i.state,
            i.author AS item_author,
            i.created_at AS item_created_at,
            i.updated_at AS item_updated_at,
            sd.author AS hit_author,
            sd.created_at AS hit_created_at,
            sd.url AS hit_url,
            COALESCE(sd.url, i.url) AS url,
            bm25(search_fts, 8.0, 1.0, 0.5) AS rank,
            snippet(search_fts, 0, '[', ']', ' ... ', 12) AS title_snippet,
            snippet(search_fts, 1, '[', ']', ' ... ', 32) AS body_snippet,
            snippet(search_fts, 2, '[', ']', ' ... ', 8) AS author_snippet
        FROM search_fts
        JOIN search_docs sd ON sd.id = search_fts.rowid
        JOIN items i ON i.id = sd.item_id
        JOIN repositories r ON r.id = sd.repo_id
        WHERE {' AND '.join(predicates)}
        ORDER BY rank ASC, i.updated_at DESC
        LIMIT ? OFFSET ?
    """
    params.extend([limit, offset])
    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError as exc:
        raise GhbbError(f"Search failed for query {text_query!r}: {exc}") from exc

    results = [_search_row_to_dict(row) for row in rows]
    return {
        "query": text_query,
        "fts_query": fts_query,
        "limit": limit,
        "offset": offset,
        "filters": {
            "repo": repo,
            "kind": normalized_kind,
            "state": state,
            "author": author,
            "label": label,
        },
        "results": results,
    }


def _search_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    snippet = row["body_snippet"] or row["title_snippet"] or row["author_snippet"] or ""
    return {
        "search_doc_id": row["search_doc_id"],
        "item_id": row["item_id"],
        "comment_id": row["comment_id"],
        "repo": row["full_name"],
        "repo_name": row["repo_name"],
        "owner": row["owner"],
        "kind": row["kind"],
        "item_key": row["item_key"],
        "number": row["number"],
        "tag_name": row["tag_name"],
        "state": row["state"],
        "title": row["title"],
        "item_author": row["item_author"],
        "item_created_at": row["item_created_at"],
        "item_updated_at": row["item_updated_at"],
        "doc_type": row["doc_type"],
        "hit_author": row["hit_author"],
        "hit_created_at": row["hit_created_at"],
        "url": row["url"],
        "rank": row["rank"],
        "title_snippet": row["title_snippet"],
        "body_snippet": row["body_snippet"],
        "snippet": snippet,
    }


def resolve_repo(conn: sqlite3.Connection, repo: str) -> sqlite3.Row:
    if "/" in repo:
        row = conn.execute("SELECT * FROM repositories WHERE full_name = ?", (repo,)).fetchone()
        if row is None:
            raise GhbbError(f"Repository not found: {repo}")
        return row
    rows = conn.execute("SELECT * FROM repositories WHERE name = ? ORDER BY full_name", (repo,)).fetchall()
    if not rows:
        raise GhbbError(f"Repository not found: {repo}")
    if len(rows) > 1:
        choices = ", ".join(row["full_name"] for row in rows)
        raise GhbbError(f"Repository name '{repo}' is ambiguous. Use one of: {choices}")
    return rows[0]


def get_item_thread(conn: sqlite3.Connection, repo: str, kind: str, key: str) -> dict[str, Any]:
    repo_row = resolve_repo(conn, repo)
    normalized_kind = normalize_kind(kind)
    if normalized_kind is None:
        raise GhbbError("Item kind is required.")
    row = conn.execute(
        """
        SELECT i.*, r.owner, r.name AS repo_name, r.full_name
        FROM items i
        JOIN repositories r ON r.id = i.repo_id
        WHERE i.repo_id = ? AND i.kind = ? AND i.item_key = ?
        """,
        (repo_row["id"], normalized_kind, str(key)),
    ).fetchone()
    if row is None:
        raise GhbbError(f"Item not found: {repo} {normalized_kind} {key}")
    return item_thread_from_row(conn, row)


def get_item_thread_by_id(conn: sqlite3.Connection, item_id: int) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT i.*, r.owner, r.name AS repo_name, r.full_name
        FROM items i
        JOIN repositories r ON r.id = i.repo_id
        WHERE i.id = ?
        """,
        (item_id,),
    ).fetchone()
    if row is None:
        raise GhbbError(f"Item not found: {item_id}")
    return item_thread_from_row(conn, row)


def item_thread_from_row(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    item_id = int(row["id"])
    labels = [label_row["label_name"] for label_row in conn.execute(
        "SELECT label_name FROM item_labels WHERE item_id = ? ORDER BY label_name",
        (item_id,),
    )]
    comments = [comment_to_dict(comment) for comment in conn.execute(
        "SELECT * FROM comments WHERE item_id = ? ORDER BY sequence, id",
        (item_id,),
    )]
    attachments = [attachment_to_dict(attachment) for attachment in conn.execute(
        "SELECT * FROM attachments WHERE item_id = ? ORDER BY id",
        (item_id,),
    )]
    release_assets = [release_asset_to_dict(asset) for asset in conn.execute(
        "SELECT * FROM release_assets WHERE item_id = ? ORDER BY name",
        (item_id,),
    )]
    return {
        "item": item_to_dict(row, labels),
        "comments": comments,
        "attachments": attachments,
        "release_assets": release_assets,
    }


def item_to_dict(row: sqlite3.Row, labels: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": row["id"],
        "repo_id": row["repo_id"],
        "repo": row["full_name"],
        "repo_name": row["repo_name"],
        "owner": row["owner"],
        "kind": row["kind"],
        "item_key": row["item_key"],
        "number": row["number"],
        "tag_name": row["tag_name"],
        "title": row["title"],
        "body": row["body"],
        "body_text": row["body_text"],
        "state": row["state"],
        "state_reason": row["state_reason"],
        "labels": labels or [],
        "author": row["author"],
        "author_association": row["author_association"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "closed_at": row["closed_at"],
        "published_at": row["published_at"],
        "url": row["url"],
        "comments_count": row["comments_count"],
        "reactions_count": row["reactions_count"],
        "merged_at": row["merged_at"],
        "is_draft": bool(row["is_draft"]) if row["is_draft"] is not None else None,
        "base_ref": row["base_ref"],
        "head_ref": row["head_ref"],
        "merge_commit_sha": row["merge_commit_sha"],
        "is_prerelease": bool(row["is_prerelease"]) if row["is_prerelease"] is not None else None,
        "is_draft_release": bool(row["is_draft_release"]) if row["is_draft_release"] is not None else None,
        "target_commitish": row["target_commitish"],
        "source_path": row["source_path"],
        "source_mtime": row["source_mtime"],
        "source_size": row["source_size"],
        "imported_at": row["imported_at"],
    }


def comment_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "item_id": row["item_id"],
        "kind": row["kind"],
        "external_id": row["external_id"],
        "parent_external_id": row["parent_external_id"],
        "sequence": row["sequence"],
        "author": row["author"],
        "author_association": row["author_association"],
        "body": row["body"],
        "body_text": row["body_text"],
        "state": row["state"],
        "path": row["path"],
        "diff_hunk": row["diff_hunk"],
        "commit_id": row["commit_id"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "submitted_at": row["submitted_at"],
        "published_at": row["published_at"],
        "url": row["url"],
        "reactions_count": row["reactions_count"],
    }


def attachment_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "item_id": row["item_id"],
        "manifest_path": row["manifest_path"],
        "local_path": row["local_path"],
        "original_url": row["original_url"],
        "original_filename": row["original_filename"],
        "saved_as": row["saved_as"],
        "content_type": row["content_type"],
        "size_bytes": row["size_bytes"],
        "success": bool(row["success"]) if row["success"] is not None else None,
        "http_status": row["http_status"],
        "downloaded_at": row["downloaded_at"],
        "error": row["error"],
    }


def release_asset_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "item_id": row["item_id"],
        "name": row["name"],
        "label": row["label"],
        "content_type": row["content_type"],
        "size_bytes": row["size_bytes"],
        "download_count": row["download_count"],
        "state": row["state"],
        "browser_download_url": row["browser_download_url"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def database_stats(conn: sqlite3.Connection, db_path: str | None = None) -> dict[str, Any]:
    last_import = conn.execute(
        """
        SELECT backup_root, started_at, finished_at, status, error
        FROM import_runs
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()

    repo_rows = conn.execute("SELECT id, owner, name, full_name FROM repositories ORDER BY full_name").fetchall()
    repositories: list[dict[str, Any]] = []
    for repo in repo_rows:
        item_counts = {
            row["kind"]: row["count"]
            for row in conn.execute(
                "SELECT kind, COUNT(*) AS count FROM items WHERE repo_id = ? GROUP BY kind",
                (repo["id"],),
            )
        }
        repositories.append(
            {
                "id": repo["id"],
                "owner": repo["owner"],
                "name": repo["name"],
                "full_name": repo["full_name"],
                "items": {
                    "issue": item_counts.get("issue", 0),
                    "pull": item_counts.get("pull", 0),
                    "discussion": item_counts.get("discussion", 0),
                    "release": item_counts.get("release", 0),
                },
            }
        )

    item_counts = {
        row["kind"]: row["count"]
        for row in conn.execute("SELECT kind, COUNT(*) AS count FROM items GROUP BY kind")
    }
    comment_counts = {
        row["kind"]: row["count"]
        for row in conn.execute("SELECT kind, COUNT(*) AS count FROM comments GROUP BY kind")
    }

    totals = {
        "repositories": conn.execute("SELECT COUNT(*) FROM repositories").fetchone()[0],
        "items": conn.execute("SELECT COUNT(*) FROM items").fetchone()[0],
        "issues": item_counts.get("issue", 0),
        "pulls": item_counts.get("pull", 0),
        "discussions": item_counts.get("discussion", 0),
        "releases": item_counts.get("release", 0),
        "comments": conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0],
        "labels": conn.execute("SELECT COUNT(*) FROM labels").fetchone()[0],
        "attachments": conn.execute("SELECT COUNT(*) FROM attachments").fetchone()[0],
        "release_assets": conn.execute("SELECT COUNT(*) FROM release_assets").fetchone()[0],
        "fts_docs": conn.execute("SELECT COUNT(*) FROM search_docs").fetchone()[0],
    }

    return {
        "db_path": db_path,
        "last_import": dict(last_import) if last_import else None,
        "repositories": repositories,
        "item_counts": {
            "issue": item_counts.get("issue", 0),
            "pull": item_counts.get("pull", 0),
            "discussion": item_counts.get("discussion", 0),
            "release": item_counts.get("release", 0),
        },
        "comment_counts": comment_counts,
        "totals": totals,
    }
