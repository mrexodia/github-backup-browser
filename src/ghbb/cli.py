from __future__ import annotations

import json
import sys
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from .config import GhbbError, get_db_path
from .db import open_existing_db, require_imported_db
from .importer import ImportSummary, run_import
from .search import database_stats, get_item_thread, search_documents

app = typer.Typer(
    help="Search and browse a local python-github-backup export.",
    no_args_is_help=True,
)
console = Console(stderr=False)
err_console = Console(stderr=True)


def _die(message: str) -> None:
    err_console.print(f"[red]Error:[/red] {message}")
    raise typer.Exit(code=1)


def _print_json(data: object) -> None:
    sys.stdout.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _open_imported_db():
    db_path_value = get_db_path()
    conn = open_existing_db(db_path_value)
    require_imported_db(conn)
    return conn, db_path_value


def _print_import_summary(summary: ImportSummary) -> None:
    console.print(f"Imported [bold]{summary.backup_root}[/bold] into [bold]{summary.db_path}[/bold]")
    console.print()
    console.print(f"Repositories: [bold]{summary.repositories}[/bold]")
    table = Table(title="Items", show_header=True, header_style="bold")
    table.add_column("kind")
    table.add_column("count", justify="right")
    for kind in ("issue", "pull", "discussion", "release"):
        table.add_row(kind, str(summary.items.get(kind, 0)))
    console.print(table)
    console.print(f"Comments:       [bold]{sum(summary.comments.values())}[/bold]")
    console.print(f"Labels:         [bold]{summary.labels}[/bold]")
    console.print(f"Attachments:    [bold]{summary.attachments}[/bold] metadata rows")
    console.print(f"Release assets: [bold]{summary.release_assets}[/bold]")
    console.print(f"FTS docs:       [bold]{summary.fts_docs}[/bold]")
    console.print(f"Warnings:       [bold]{summary.warnings}[/bold]")
    console.print(f"Elapsed:        {summary.elapsed_seconds:.3f}s")
    if summary.warning_messages:
        console.print("\n[bold yellow]Warnings (first 50):[/bold yellow]")
        for message in summary.warning_messages:
            console.print(f"- {message}")


def _print_repo_table(repositories: list[dict]) -> None:
    table = Table(title="Repositories", show_header=True, header_style="bold")
    table.add_column("repo")
    for kind in ("issue", "pull", "discussion", "release"):
        table.add_column(kind, justify="right")
    for repo in repositories:
        items = repo.get("items", {})
        table.add_row(
            repo.get("full_name", ""),
            str(items.get("issue", 0)),
            str(items.get("pull", 0)),
            str(items.get("discussion", 0)),
            str(items.get("release", 0)),
        )
    console.print(table)


def _print_stats(stats_data: dict) -> None:
    console.print(f"DB: [bold]{stats_data.get('db_path') or get_db_path()}[/bold]")
    last_import = stats_data.get("last_import")
    if last_import:
        console.print(
            "Last import: "
            f"{last_import.get('status')} from {last_import.get('backup_root')} "
            f"finished {last_import.get('finished_at')}"
        )
    console.print()

    _print_repo_table(stats_data.get("repositories", []))

    totals = stats_data.get("totals", {})
    console.print(f"Items:          [bold]{totals.get('items', 0)}[/bold]")
    console.print(f"Comments:       [bold]{totals.get('comments', 0)}[/bold]")
    console.print(f"Labels:         [bold]{totals.get('labels', 0)}[/bold]")
    console.print(f"Attachments:    [bold]{totals.get('attachments', 0)}[/bold]")
    console.print(f"Release assets: [bold]{totals.get('release_assets', 0)}[/bold]")
    console.print(f"FTS docs:       [bold]{totals.get('fts_docs', 0)}[/bold]")


def _print_repos(stats_data: dict) -> None:
    console.print(f"DB: [bold]{stats_data.get('db_path') or get_db_path()}[/bold]")
    last_import = stats_data.get("last_import")
    if last_import:
        console.print(f"Last import: {last_import.get('status')} finished {last_import.get('finished_at')}")
    console.print()
    _print_repo_table(stats_data.get("repositories", []))


def _print_search_results(data: dict) -> None:
    results = data.get("results", [])
    if not results:
        console.print("No results.")
        return
    table = Table(show_header=True, header_style="bold")
    table.add_column("score", justify="right", no_wrap=True)
    table.add_column("repo", no_wrap=True)
    table.add_column("kind", no_wrap=True)
    table.add_column("key", no_wrap=True)
    table.add_column("state", no_wrap=True)
    table.add_column("title")
    table.add_column("hit", no_wrap=True)
    for result in results:
        hit = result.get("doc_type") or "item"
        if result.get("hit_author"):
            hit = f"{hit} by {result['hit_author']}"
        table.add_row(
            f"{result.get('rank', 0):.3g}",
            result.get("repo_name") or result.get("repo") or "",
            result.get("kind") or "",
            str(result.get("item_key") or ""),
            result.get("state") or "",
            result.get("title") or "",
            hit,
        )
    console.print(table)
    console.print()
    for index, result in enumerate(results, start=1):
        follow_up = f"ghbb show {result.get('repo_name')} {result.get('kind')} {result.get('item_key')}"
        console.print(f"[bold]{index}. {result.get('repo')} {result.get('kind')} {result.get('item_key')}[/bold]  [dim]{follow_up}[/dim]")
        snippet = result.get("snippet") or ""
        if snippet:
            console.print(snippet, markup=False)
        console.print()


def _print_thread(thread: dict) -> None:
    item = thread["item"]
    console.rule(f"{item['repo']} {item['kind']} {item['item_key']}")
    console.print(f"[bold]{item['title']}[/bold]")
    if item.get("url"):
        console.print(item["url"])
    meta = [
        f"state={item.get('state')}",
        f"author={item.get('author')}",
        f"created={item.get('created_at')}",
        f"updated={item.get('updated_at')}",
    ]
    if item.get("closed_at"):
        meta.append(f"closed={item.get('closed_at')}")
    if item.get("published_at"):
        meta.append(f"published={item.get('published_at')}")
    if item.get("merged_at"):
        meta.append(f"merged={item.get('merged_at')}")
    console.print(" | ".join(part for part in meta if not part.endswith("=None")))
    if item.get("labels"):
        console.print("labels: " + ", ".join(item["labels"]))
    console.print()
    console.rule("body", style="dim")
    console.print(item.get("body") or "", markup=False)

    comments = thread.get("comments", [])
    if comments:
        console.rule(f"comments / reviews ({len(comments)})", style="dim")
        for comment in comments:
            when = comment.get("created_at") or comment.get("submitted_at") or comment.get("published_at") or ""
            header = f"[{comment.get('sequence')}] {comment.get('kind')} by {comment.get('author') or 'unknown'} {when}"
            console.print(f"[bold]{header}[/bold]")
            if comment.get("state"):
                console.print(f"state: {comment['state']}")
            if comment.get("path"):
                console.print(f"path: {comment['path']}")
            if comment.get("url"):
                console.print(comment["url"])
            if comment.get("diff_hunk"):
                console.print(comment["diff_hunk"], markup=False)
            console.print(comment.get("body") or "", markup=False)
            console.print()

    attachments = thread.get("attachments", [])
    if attachments:
        console.rule(f"attachments ({len(attachments)})", style="dim")
        for attachment in attachments:
            console.print(
                f"- {attachment.get('original_filename') or attachment.get('saved_as') or attachment.get('original_url')} "
                f"[{attachment.get('content_type') or 'unknown'}, {attachment.get('size_bytes') or 0} bytes, "
                f"success={attachment.get('success')}]"
            )
            if attachment.get("original_url"):
                console.print(f"  url: {attachment['original_url']}")
            if attachment.get("local_path"):
                console.print(f"  local metadata path: {attachment['local_path']}")

    release_assets = thread.get("release_assets", [])
    if release_assets:
        console.rule(f"release assets ({len(release_assets)})", style="dim")
        for asset in release_assets:
            console.print(
                f"- {asset.get('name')} [{asset.get('content_type') or 'unknown'}, "
                f"{asset.get('size_bytes') or 0} bytes, downloads={asset.get('download_count') or 0}]"
            )
            if asset.get("browser_download_url"):
                console.print(f"  {asset['browser_download_url']}")


@app.command("db-path")
def db_path() -> None:
    """Print the database path resolved from GHBB_DB or ./ghbb.db."""

    console.print(str(get_db_path()))


@app.command("import")
def import_command(
    backup_root: Optional[str] = typer.Argument(None, metavar="[BACKUP_ROOT]"),
    quiet: bool = typer.Option(False, "--quiet", help="Suppress progress output."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Import a backup into the current database."""

    try:
        summary = run_import(backup_root, quiet=quiet or json_output)
    except GhbbError as exc:
        _die(str(exc))
    if json_output:
        _print_json(summary.to_dict())
    elif not quiet:
        _print_import_summary(summary)


@app.command()
def stats(json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON.")) -> None:
    """Print database statistics."""

    try:
        conn, db_path_value = _open_imported_db()
        stats_data = database_stats(conn, str(db_path_value))
        conn.close()
    except GhbbError as exc:
        _die(str(exc))
    if json_output:
        _print_json(stats_data)
    else:
        _print_stats(stats_data)


@app.command()
def repos(json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON.")) -> None:
    """List imported repositories and counts."""

    try:
        conn, db_path_value = _open_imported_db()
        stats_data = database_stats(conn, str(db_path_value))
        conn.close()
    except GhbbError as exc:
        _die(str(exc))
    if json_output:
        _print_json({"repositories": stats_data["repositories"]})
    else:
        _print_repos({"db_path": str(db_path_value), "last_import": stats_data.get("last_import"), "repositories": stats_data["repositories"]})


@app.command()
def search(
    query: list[str] = typer.Argument(..., metavar="QUERY...", help="Search terms. Quote phrases in your shell."),
    repo: Optional[str] = typer.Option(None, "--repo", help="Repo name or full name."),
    kind: Optional[str] = typer.Option(None, "--kind", help="issue, pull, discussion, or release."),
    state: Optional[str] = typer.Option(None, "--state", help="Item state."),
    author: Optional[str] = typer.Option(None, "--author", help="Item or hit author."),
    label: Optional[str] = typer.Option(None, "--label", help="Item label."),
    limit: int = typer.Option(20, "--limit", min=1, help="Maximum number of results."),
    offset: int = typer.Option(0, "--offset", min=0, help="Result offset."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Search issue, pull request, discussion, release, and comment text."""

    try:
        conn, _ = _open_imported_db()
        data = search_documents(
            conn,
            query,
            repo=repo,
            kind=kind,
            state=state,
            author=author,
            label=label,
            limit=limit,
            offset=offset,
        )
        conn.close()
    except GhbbError as exc:
        _die(str(exc))
    if json_output:
        _print_json(data)
    else:
        _print_search_results(data)


@app.command()
def show(
    repo: str = typer.Argument(..., help="Repo name or full name, e.g. ggml or ggml-org/ggml."),
    kind: str = typer.Argument(..., help="issue, pull, discussion, or release."),
    key: str = typer.Argument(..., help="Issue/PR/discussion number or release tag."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Show an item/thread by repo, kind, and key."""

    try:
        conn, _ = _open_imported_db()
        thread = get_item_thread(conn, repo, kind, key)
        conn.close()
    except GhbbError as exc:
        _die(str(exc))
    if json_output:
        _print_json(thread)
    else:
        _print_thread(thread)


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Host interface to bind."),
    port: int = typer.Option(8765, "--port", help="TCP port to bind."),
    reload: bool = typer.Option(False, "--reload", help="Reload on code changes."),
) -> None:
    """Run the local web UI and JSON API."""

    try:
        conn, _ = _open_imported_db()
        conn.close()
    except GhbbError as exc:
        _die(str(exc))
    console.print(f"Serving ghbb at http://{host}:{port}/")
    import uvicorn

    if reload:
        uvicorn.run("ghbb.web:create_app", factory=True, host=host, port=port, reload=True)
    else:
        from .web import create_app

        uvicorn.run(create_app(get_db_path()), host=host, port=port)


def main() -> None:
    try:
        app()
    except GhbbError as exc:
        _die(str(exc))


if __name__ == "__main__":
    main()
