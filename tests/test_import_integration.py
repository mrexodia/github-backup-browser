import json
from pathlib import Path

from ghbb.db import connect_db, ensure_schema
from ghbb.importer import run_import
from ghbb.search import get_item_thread, search_documents


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_tiny_backup_import_search_and_show(tmp_path: Path, monkeypatch) -> None:
    backup = tmp_path / "backup"
    repo_dir = backup / "repositories" / "ggml"
    write_json(
        repo_dir / "labels" / "labels.json",
        [
            {
                "name": "question",
                "color": "d876e3",
                "default": False,
                "url": "https://api.github.com/repos/ggml-org/ggml/labels/question",
            }
        ],
    )
    write_json(
        repo_dir / "issues" / "1.json",
        {
            "repository_url": "https://api.github.com/repos/ggml-org/ggml",
            "html_url": "https://github.com/ggml-org/ggml/issues/1",
            "number": 1,
            "title": "Implement gpt2tc with ggml",
            "body": "Fabrice Bellard and KV cache notes",
            "state": "open",
            "user": {"login": "alice"},
            "labels": [{"name": "question"}],
            "comments": 1,
            "comment_data": [
                {
                    "id": 101,
                    "body": "A searchable comment about ggml_backend_cuda",
                    "user": {"login": "bob"},
                    "created_at": "2024-01-02T00:00:00Z",
                    "html_url": "https://github.com/ggml-org/ggml/issues/1#issuecomment-101",
                }
            ],
        },
    )
    write_json(
        repo_dir / "issues" / "attachments" / "1" / "manifest.json",
        {
            "item_number": 1,
            "attachments": [
                {
                    "url": "https://github.com/user-attachments/assets/abc",
                    "success": True,
                    "http_status": 200,
                    "content_type": "text/plain",
                    "original_filename": "note.txt",
                    "saved_as": "abc.txt",
                    "size_bytes": 12,
                }
            ],
        },
    )

    db_path = tmp_path / "ghbb.db"
    monkeypatch.setenv("GHBB_DB", str(db_path))
    summary = run_import(backup, quiet=True)
    assert summary.repositories == 1
    assert summary.items["issue"] == 1
    assert summary.attachments == 1

    conn = connect_db(db_path)
    ensure_schema(conn)
    results = search_documents(conn, "Fabrice Bellard", limit=5)["results"]
    assert results and results[0]["repo"] == "ggml-org/ggml"
    comment_results = search_documents(conn, "ggml_backend_cuda", limit=5)["results"]
    assert comment_results and comment_results[0]["comment_id"] is not None
    thread = get_item_thread(conn, "ggml", "issue", "1")
    assert thread["item"]["body"].startswith("Fabrice Bellard")
    assert len(thread["comments"]) == 1
    assert thread["attachments"][0]["original_filename"] == "note.txt"
    conn.close()
