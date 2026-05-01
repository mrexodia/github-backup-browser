from __future__ import annotations

import json
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from .config import GhbbError, get_db_path
from .db import open_existing_db, require_imported_db
from .importer import ImportSummary, run_import
from .search import database_stats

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
    console.print(json.dumps(data, indent=2, ensure_ascii=False))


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

    table = Table(title="Repositories", show_header=True, header_style="bold")
    table.add_column("repo")
    for kind in ("issue", "pull", "discussion", "release"):
        table.add_column(kind, justify="right")
    for repo in stats_data.get("repositories", []):
        items = repo.get("items", {})
        table.add_row(
            repo.get("full_name", ""),
            str(items.get("issue", 0)),
            str(items.get("pull", 0)),
            str(items.get("discussion", 0)),
            str(items.get("release", 0)),
        )
    console.print(table)

    totals = stats_data.get("totals", {})
    console.print(f"Items:          [bold]{totals.get('items', 0)}[/bold]")
    console.print(f"Comments:       [bold]{totals.get('comments', 0)}[/bold]")
    console.print(f"Labels:         [bold]{totals.get('labels', 0)}[/bold]")
    console.print(f"Attachments:    [bold]{totals.get('attachments', 0)}[/bold]")
    console.print(f"Release assets: [bold]{totals.get('release_assets', 0)}[/bold]")
    console.print(f"FTS docs:       [bold]{totals.get('fts_docs', 0)}[/bold]")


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
        db_path_value = get_db_path()
        conn = open_existing_db(db_path_value)
        require_imported_db(conn)
        stats_data = database_stats(conn, str(db_path_value))
        conn.close()
    except GhbbError as exc:
        _die(str(exc))
    if json_output:
        _print_json(stats_data)
    else:
        _print_stats(stats_data)


def main() -> None:
    try:
        app()
    except GhbbError as exc:
        _die(str(exc))


if __name__ == "__main__":
    main()
