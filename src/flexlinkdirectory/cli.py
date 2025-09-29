from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import typer
from rich import print
from rich.table import Table

from .core import IN_PROGRESS, ensure_dest_root, mirror_tree_with_hardlinks, preflight_or_raise
from .sync import sync_missing_files
from .util import Parity, Summary, configure_logging, FlexlinkError
from .watcher import start_bidirectional_watch

logger = logging.getLogger("flexlinkdirectory.cli")

app = typer.Typer(add_completion=False, no_args_is_help=True)


@app.callback()
def main(
    ctx: typer.Context,
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview actions without making changes."),
    parity_dir: Optional[Path] = typer.Option(
        None,
        "--parity-dir",
        help="Directory to store parity/conflict logs (defaults to DEST/.flexlink_parity).",
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Assume 'yes' for confirmation prompts."),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose logging."),
    preserve_symlinks: bool = typer.Option(
        False,
        "--preserve-symlinks",
        help="Copy symlinks as symlinks rather than resolving and hardlinking them.",
    ),
) -> None:
    """Common options shared across commands."""

    configure_logging(verbose)
    ctx.obj = {
        "dry_run": dry_run,
        "parity_dir": parity_dir,
        "yes": yes,
        "verbose": verbose,
        "preserve_symlinks": preserve_symlinks,
    }


def _handle_error(error: FlexlinkError) -> None:
    print(f"[red]{error}[/red]")
    raise typer.Exit(1)


def _summary_table(summary: Summary) -> Table:
    table = Table(title="Run Summary", show_header=True, header_style="bold")
    table.add_column("Metric")
    table.add_column("Count", justify="right")
    for key, value in summary.as_dict().items():
        table.add_row(key.replace("_", " "), str(value))
    return table


def _confirm(prompt: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    return typer.confirm(prompt)


@app.command()
def create(
    source: Path = typer.Argument(..., exists=True, dir_okay=True, file_okay=False),
    dest: Path = typer.Argument(..., dir_okay=True, file_okay=False),
) -> None:
    ctx = typer.get_current_context()
    dry_run: bool = ctx.obj["dry_run"]
    yes: bool = ctx.obj["yes"]
    preserve_symlinks: bool = ctx.obj["preserve_symlinks"]
    parity_override: Optional[Path] = ctx.obj["parity_dir"]

    try:
        preflight_or_raise(source, dest)
    except FlexlinkError as error:
        _handle_error(error)

    if dest.exists() and any(dest.iterdir()):
        print("[red]Destination exists and is not empty. Use `flexlinkdirectory sync` instead.[/red]")
        raise typer.Exit(2)

    dest_root = dest if dry_run and not dest.exists() else ensure_dest_root(dest, source)
    parity = Parity(parity_override or (dest_root / ".flexlink_parity"))

    marker = dest_root / IN_PROGRESS
    marker_created = False
    if marker.exists():
        print("[yellow]Previous run did not complete cleanly; resuming.[/yellow]")
    if not dry_run:
        marker.touch(exist_ok=True)
        marker_created = True

    summary = Summary()
    try:
        mirror_tree_with_hardlinks(
            source,
            dest_root,
            parity,
            dry_run,
            summary,
            preserve_symlinks=preserve_symlinks,
            follow_symlinks=not preserve_symlinks,
        )
        print(_summary_table(summary))
    finally:
        if marker_created:
            try:
                marker.unlink()
            except FileNotFoundError:
                pass

    if _confirm("Enable watchdog to maintain sync?", yes):
        print("[bold]Starting watchdog. Press Ctrl+C to stop.[/bold]")
        start_bidirectional_watch(
            source,
            dest_root,
            parity,
            dry_run,
            preserve_symlinks=preserve_symlinks,
        )


@app.command()
def sync(
    source: Path = typer.Argument(..., exists=True, dir_okay=True, file_okay=False),
    dest: Path = typer.Argument(..., dir_okay=True, file_okay=False),
) -> None:
    ctx = typer.get_current_context()
    dry_run: bool = ctx.obj["dry_run"]
    yes: bool = ctx.obj["yes"]
    preserve_symlinks: bool = ctx.obj["preserve_symlinks"]
    parity_override: Optional[Path] = ctx.obj["parity_dir"]

    try:
        preflight_or_raise(source, dest)
    except FlexlinkError as error:
        _handle_error(error)

    parity = Parity(parity_override or (dest / ".flexlink_parity"))

    marker = dest / IN_PROGRESS
    marker_created = False
    if marker.exists():
        print("[yellow]Previous run did not complete cleanly; resuming.[/yellow]")
    if not dry_run:
        marker.touch(exist_ok=True)
        marker_created = True

    summary = Summary()
    try:
        sync_missing_files(
            source,
            dest,
            parity,
            dry_run,
            summary,
            preserve_symlinks=preserve_symlinks,
            follow_symlinks=not preserve_symlinks,
        )
        print(_summary_table(summary))
    finally:
        if marker_created:
            try:
                marker.unlink()
            except FileNotFoundError:
                pass

    if _confirm("Enable watchdog to maintain sync?", yes):
        print("[bold]Starting watchdog. Press Ctrl+C to stop.[/bold]")
        start_bidirectional_watch(
            source,
            dest,
            parity,
            dry_run,
            preserve_symlinks=preserve_symlinks,
        )


@app.command()
def watchdog(
    source: Path = typer.Argument(..., exists=True, dir_okay=True, file_okay=False),
    dest: Path = typer.Argument(..., dir_okay=True, file_okay=False),
) -> None:
    ctx = typer.get_current_context()
    dry_run: bool = ctx.obj["dry_run"]
    preserve_symlinks: bool = ctx.obj["preserve_symlinks"]
    parity_override: Optional[Path] = ctx.obj["parity_dir"]

    try:
        preflight_or_raise(source, dest)
    except FlexlinkError as error:
        _handle_error(error)

    parity = Parity(parity_override or (dest / ".flexlink_parity"))
    print("[bold]Starting watchdog. Press Ctrl+C to stop.[/bold]")
    start_bidirectional_watch(
        source,
        dest,
        parity,
        dry_run,
        preserve_symlinks=preserve_symlinks,
    )


__all__ = ["app"]
