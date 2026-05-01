from __future__ import annotations

import sqlite3
from typing import Any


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
