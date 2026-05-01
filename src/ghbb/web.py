from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from .config import GhbbError, get_db_path
from .db import open_existing_db, require_imported_db
from .render import render_markdown
from .search import database_stats, get_item_thread, get_item_thread_by_id, normalize_kind, search_documents

PACKAGE_DIR = Path(__file__).parent
TEMPLATE_DIR = PACKAGE_DIR / "templates"
STATIC_DIR = PACKAGE_DIR / "static"

templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
templates.env.filters["markdown"] = lambda value: Markup(render_markdown(value))


def local_item_path(item: Mapping[str, Any]) -> str:
    """Return a local path that mirrors GitHub's item URL shape."""

    repo_full = str(item.get("repo") or "")
    owner = str(item.get("owner") or "")
    repo_name = str(item.get("repo_name") or "")
    if (not owner or not repo_name) and "/" in repo_full:
        owner, repo_name = repo_full.split("/", 1)
    kind = str(item.get("kind") or "")
    key = str(item.get("item_key") or item.get("number") or item.get("tag_name") or item.get("id") or "")
    if not owner or not repo_name or not kind or not key:
        item_id = item.get("item_id") or item.get("id")
        return f"/items/{quote(str(item_id), safe='')}"

    owner_q = quote(owner, safe="")
    repo_q = quote(repo_name, safe="")
    key_q = quote(key, safe="")
    if kind == "issue":
        return f"/{owner_q}/{repo_q}/issues/{key_q}"
    if kind == "pull":
        return f"/{owner_q}/{repo_q}/pull/{key_q}"
    if kind == "discussion":
        return f"/{owner_q}/{repo_q}/discussions/{key_q}"
    if kind == "release":
        return f"/{owner_q}/{repo_q}/releases/tag/{key_q}"
    item_id = item.get("item_id") or item.get("id")
    return f"/items/{quote(str(item_id), safe='')}"


templates.env.globals["local_item_path"] = local_item_path


def create_app(db_path: str | Path | None = None) -> FastAPI:
    app = FastAPI(title="ghbb", version="0.1.0")
    app.state.db_path = Path(db_path).expanduser().resolve() if db_path else get_db_path()
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def open_conn():
        conn = open_existing_db(app.state.db_path)
        require_imported_db(conn)
        return conn

    def base_context(request: Request, conn=None, error: str | None = None) -> dict[str, Any]:
        stats_data = None
        if conn is not None:
            stats_data = database_stats(conn, str(app.state.db_path))
        return {
            "request": request,
            "db_path": str(app.state.db_path),
            "stats": stats_data,
            "last_import": stats_data.get("last_import") if stats_data else None,
            "error": error,
        }

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        conn = None
        try:
            conn = open_conn()
            ctx = base_context(request, conn)
            ctx["repositories"] = ctx["stats"]["repositories"]
            return templates.TemplateResponse(request, "index.html", ctx)
        except GhbbError as exc:
            return templates.TemplateResponse(request, "index.html", base_context(request, error=str(exc)))
        finally:
            if conn is not None:
                conn.close()

    @app.get("/search", response_class=HTMLResponse)
    def search_page(
        request: Request,
        q: str = "",
        repo: str | None = None,
        kind: str | None = None,
        state: str | None = None,
        author: str | None = None,
        label: str | None = None,
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        conn = None
        try:
            conn = open_conn()
            data = None
            if q.strip():
                data = search_documents(
                    conn,
                    q,
                    repo=repo,
                    kind=kind,
                    state=state,
                    author=author,
                    label=label,
                    limit=limit,
                    offset=offset,
                )
            else:
                data = {
                    "query": q,
                    "limit": limit,
                    "offset": offset,
                    "filters": {"repo": repo, "kind": kind, "state": state, "author": author, "label": label},
                    "results": [],
                }
            ctx = base_context(request, conn)
            ctx.update({"search": data, "q": q, "repo": repo, "kind": kind, "state": state, "author": author, "label": label})
            return templates.TemplateResponse(request, "search.html", ctx)
        except GhbbError as exc:
            ctx = base_context(request, conn, str(exc)) if conn else base_context(request, error=str(exc))
            ctx.update({"search": None, "q": q, "repo": repo, "kind": kind, "state": state, "author": author, "label": label})
            return templates.TemplateResponse(request, "search.html", ctx, status_code=400)
        finally:
            if conn is not None:
                conn.close()

    @app.get("/repos", response_class=HTMLResponse)
    def repos_page(request: Request):
        conn = None
        try:
            conn = open_conn()
            ctx = base_context(request, conn)
            ctx["repositories"] = ctx["stats"]["repositories"]
            return templates.TemplateResponse(request, "repos.html", ctx)
        except GhbbError as exc:
            return templates.TemplateResponse(request, "repos.html", base_context(request, error=str(exc)), status_code=400)
        finally:
            if conn is not None:
                conn.close()

    @app.get("/repos/{owner}/{repo}", response_class=HTMLResponse)
    def repo_page(
        request: Request,
        owner: str,
        repo: str,
        kind: str | None = None,
        state: str | None = None,
        limit: int = Query(100, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ):
        conn = None
        try:
            conn = open_conn()
            repo_row = conn.execute("SELECT * FROM repositories WHERE owner = ? AND name = ?", (owner, repo)).fetchone()
            if repo_row is None:
                raise GhbbError(f"Repository not found: {owner}/{repo}")
            items, total = _repo_items(conn, int(repo_row["id"]), kind=kind, state=state, limit=limit, offset=offset)
            ctx = base_context(request, conn)
            ctx.update({"repo": dict(repo_row), "items": items, "total": total, "kind": kind, "state": state, "limit": limit, "offset": offset})
            return templates.TemplateResponse(request, "repo.html", ctx)
        except GhbbError as exc:
            ctx = base_context(request, conn, str(exc)) if conn else base_context(request, error=str(exc))
            return templates.TemplateResponse(request, "repo.html", ctx, status_code=404)
        finally:
            if conn is not None:
                conn.close()

    def render_thread_by_key(request: Request, owner: str, repo: str, kind: str, key: str):
        conn = None
        try:
            conn = open_conn()
            thread = get_item_thread(conn, f"{owner}/{repo}", kind, key)
            ctx = base_context(request, conn)
            ctx["thread"] = thread
            return templates.TemplateResponse(request, "item.html", ctx)
        except GhbbError as exc:
            ctx = base_context(request, conn, str(exc)) if conn else base_context(request, error=str(exc))
            return templates.TemplateResponse(request, "item.html", ctx, status_code=404)
        finally:
            if conn is not None:
                conn.close()

    @app.get("/items/{item_id}", response_class=HTMLResponse)
    def item_page(request: Request, item_id: int):
        conn = None
        try:
            conn = open_conn()
            thread = get_item_thread_by_id(conn, item_id)
            ctx = base_context(request, conn)
            ctx["thread"] = thread
            return templates.TemplateResponse(request, "item.html", ctx)
        except GhbbError as exc:
            ctx = base_context(request, conn, str(exc)) if conn else base_context(request, error=str(exc))
            return templates.TemplateResponse(request, "item.html", ctx, status_code=404)
        finally:
            if conn is not None:
                conn.close()

    @app.get("/api/stats")
    def api_stats():
        conn = _api_conn(open_conn)
        try:
            return database_stats(conn, str(app.state.db_path))
        finally:
            conn.close()

    @app.get("/api/repos")
    def api_repos():
        conn = _api_conn(open_conn)
        try:
            return {"repositories": database_stats(conn, str(app.state.db_path))["repositories"]}
        finally:
            conn.close()

    @app.get("/api/search")
    def api_search(
        q: str,
        repo: str | None = None,
        kind: str | None = None,
        state: str | None = None,
        author: str | None = None,
        label: str | None = None,
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        conn = _api_conn(open_conn)
        try:
            return search_documents(conn, q, repo=repo, kind=kind, state=state, author=author, label=label, limit=limit, offset=offset)
        except GhbbError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            conn.close()

    @app.get("/api/items/{item_id}")
    def api_item(item_id: int):
        conn = _api_conn(open_conn)
        try:
            return get_item_thread_by_id(conn, item_id)
        except GhbbError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        finally:
            conn.close()

    @app.get("/{owner}/{repo}/issues/{number}", response_class=HTMLResponse)
    def github_issue_page(request: Request, owner: str, repo: str, number: int):
        return render_thread_by_key(request, owner, repo, "issue", str(number))

    @app.get("/{owner}/{repo}/pull/{number}", response_class=HTMLResponse)
    def github_pull_page(request: Request, owner: str, repo: str, number: int):
        return render_thread_by_key(request, owner, repo, "pull", str(number))

    @app.get("/{owner}/{repo}/pulls/{number}", response_class=HTMLResponse)
    def github_pulls_page(request: Request, owner: str, repo: str, number: int):
        return render_thread_by_key(request, owner, repo, "pull", str(number))

    @app.get("/{owner}/{repo}/discussions/{number}", response_class=HTMLResponse)
    def github_discussion_page(request: Request, owner: str, repo: str, number: int):
        return render_thread_by_key(request, owner, repo, "discussion", str(number))

    @app.get("/{owner}/{repo}/releases/tag/{tag:path}", response_class=HTMLResponse)
    def github_release_page(request: Request, owner: str, repo: str, tag: str):
        return render_thread_by_key(request, owner, repo, "release", tag)

    @app.get("/{owner}/{repo}", response_class=HTMLResponse)
    def github_repo_page(
        request: Request,
        owner: str,
        repo: str,
        kind: str | None = None,
        state: str | None = None,
        limit: int = Query(100, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ):
        return repo_page(request, owner, repo, kind=kind, state=state, limit=limit, offset=offset)

    return app


def _api_conn(open_conn_func):
    try:
        return open_conn_func()
    except GhbbError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _repo_items(conn, repo_id: int, *, kind: str | None, state: str | None, limit: int, offset: int):
    predicates = ["i.repo_id = ?"]
    params: list[Any] = [repo_id]
    normalized_kind = normalize_kind(kind)
    if normalized_kind:
        predicates.append("i.kind = ?")
        params.append(normalized_kind)
    if state:
        predicates.append("i.state = ?")
        params.append(state)
    where = " AND ".join(predicates)
    total = conn.execute(f"SELECT COUNT(*) FROM items i WHERE {where}", params).fetchone()[0]
    rows = conn.execute(
        f"""
        SELECT i.*, r.owner, r.name AS repo_name, r.full_name
        FROM items i
        JOIN repositories r ON r.id = i.repo_id
        WHERE {where}
        ORDER BY COALESCE(i.updated_at, i.published_at, i.created_at, '') DESC, i.id DESC
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()
    items = []
    for row in rows:
        items.append(
            {
                "id": row["id"],
                "repo": row["full_name"],
                "owner": row["owner"],
                "repo_name": row["repo_name"],
                "kind": row["kind"],
                "item_key": row["item_key"],
                "number": row["number"],
                "tag_name": row["tag_name"],
                "title": row["title"],
                "state": row["state"],
                "author": row["author"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "published_at": row["published_at"],
                "comments_count": row["comments_count"],
                "url": row["url"],
            }
        )
    return items, total
