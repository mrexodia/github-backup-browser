from __future__ import annotations

from typing import Optional

import typer
from rich.console import Console

from .config import GhbbError, get_db_path

app = typer.Typer(
    help="Search and browse a local python-github-backup export.",
    no_args_is_help=True,
)
console = Console(stderr=False)
err_console = Console(stderr=True)


def _die(message: str) -> None:
    err_console.print(f"[red]Error:[/red] {message}")
    raise typer.Exit(code=1)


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

    _ = (backup_root, quiet, json_output)
    _die("Import is not implemented yet.")


@app.command()
def stats(json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON.")) -> None:
    """Print database statistics."""

    _ = json_output
    _die("Stats are not implemented yet.")


def main() -> None:
    try:
        app()
    except GhbbError as exc:
        _die(str(exc))


if __name__ == "__main__":
    main()
