from __future__ import annotations

import logging
import os
from pathlib import Path

from .util import (
    FlexlinkError,
    LINK_LIMIT_WARNING,
    Parity,
    Summary,
    current_link_count,
    directory_mode,
    ensure_directory,
    hardlink,
    is_regular_file,
    iter_dirs_streaming,
    iter_files_streaming,
    link_count_near_limit,
    retry,
    safe_relative_to,
    safe_samefile,
    same_device,
    supports_hardlinks,
    symlink,
)

logger = logging.getLogger("flexlinkdirectory.core")

IN_PROGRESS = ".flexlink_in_progress"


def preflight_or_raise(source: Path, dest: Path, *, require_hardlinks: bool = True) -> None:
    """Validate inputs before performing filesystem operations."""

    if not source.exists() or not source.is_dir():
        raise FlexlinkError(f"Source does not exist or is not a directory: {source}")

    if dest.exists() and not dest.is_dir():
        raise FlexlinkError(f"Destination exists and is not a directory: {dest}")

    if not same_device(source, dest):
        raise FlexlinkError(
            "Source and destination are on different volumes/devices. Hardlinks require a shared filesystem."
        )

    if require_hardlinks and not supports_hardlinks(dest if dest.exists() else dest.parent):
        raise FlexlinkError("Destination filesystem does not support hardlinks (probe failed).")


def ensure_dest_root(dest: Path, source: Path) -> Path:
    """Ensure the destination root directory exists for mirroring operations."""

    if dest.exists() and dest.is_dir():
        return dest
    if dest.exists() and dest.is_file():
        raise FlexlinkError(f"Destination exists and is a file: {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def _ensure_dir_for(relative: Path, src_root: Path, dest_root: Path, *, dry_run: bool, summary: Summary) -> None:
    if not relative:
        return
    dest_dir = dest_root / relative
    if dest_dir.exists():
        return
    mode = directory_mode(src_root / relative)
    ensure_directory(dest_dir, mode=mode, dry_run=dry_run)
    summary.bump("created_dirs")


def _handle_existing_destination(
    *,
    destination: Path,
    link_source: Path,
    parity: Parity,
    relative: Path,
    summary: Summary,
) -> bool:
    if not destination.exists():
        return False
    if safe_samefile(destination, link_source):
        summary.bump("skipped_existing")
        return True
    parity.record_conflict(
        rel_path=relative,
        reason="Destination path already exists and differs from the source",
        source=link_source,
        destination=destination,
    )
    summary.bump("skipped_conflicts")
    return True


def _link_symlink(
    *,
    source: Path,
    destination: Path,
    relative: Path,
    parity: Parity,
    dry_run: bool,
    summary: Summary,
) -> None:
    try:
        target = os.readlink(source)
    except OSError as exc:
        parity.record_conflict(
            rel_path=relative,
            reason=f"Unable to read symlink target: {exc}",
            source=source,
            destination=destination,
        )
        summary.bump("skipped_conflicts")
        return

    if destination.exists():
        try:
            if destination.is_symlink() and os.readlink(destination) == target:
                summary.bump("skipped_existing")
                return
        except OSError as exc:
            logger.debug("Failed to inspect destination symlink %s: %s", destination, exc)
        parity.record_conflict(
            rel_path=relative,
            reason="Destination already exists and conflicts with expected symlink",
            source=source,
            destination=destination,
        )
        summary.bump("skipped_conflicts")
        return

    if dry_run:
        logger.info("Would create symlink %s -> %s", destination, target)
        summary.bump("symlinks_made")
        return

    ensure_directory(destination.parent, dry_run=False)
    try:
        symlink(target, destination, target_is_directory=source.is_dir())
        summary.bump("symlinks_made")
    except OSError as exc:
        logger.error("Failed to create symlink %s -> %s: %s", destination, target, exc)
        summary.bump("errors")


def _link_hardlink(
    *,
    source: Path,
    destination: Path,
    relative: Path,
    parity: Parity,
    dry_run: bool,
    summary: Summary,
) -> None:
    link_source = source
    if source.is_symlink():
        try:
            link_source = source.resolve(strict=True)
        except FileNotFoundError:
            parity.record_conflict(
                rel_path=relative,
                reason="Symlink could not be resolved (dangling)",
                source=source,
                destination=destination,
            )
            summary.bump("skipped_conflicts")
            return

    if not is_regular_file(link_source, follow_symlinks=True):
        parity.record_conflict(
            rel_path=relative,
            reason="Source is not a regular file (skipping)",
            source=link_source,
            destination=destination,
        )
        summary.bump("skipped_non_regular")
        return

    if link_count_near_limit(link_source):
        count = current_link_count(link_source)
        parity.record_conflict(
            rel_path=relative,
            reason=f"approaching filesystem arity limit ({count} >= {LINK_LIMIT_WARNING})",
            source=link_source,
            destination=destination,
        )
        summary.bump("skipped_conflicts")
        return

    if _handle_existing_destination(
        destination=destination,
        link_source=link_source,
        parity=parity,
        relative=relative,
        summary=summary,
    ):
        return

    if dry_run:
        logger.info("Would create hardlink %s -> %s", destination, link_source)
        summary.bump("hardlinks_made")
        return

    ensure_directory(destination.parent, dry_run=False, mode=directory_mode(link_source.parent))
    try:
        retry(lambda: hardlink(link_source, destination))
        summary.bump("hardlinks_made")
    except OSError as exc:
        logger.error("Failed to create hardlink %s -> %s: %s", destination, link_source, exc)
        summary.bump("errors")


def link_file(
    source: Path,
    dest_root: Path,
    relative: Path,
    *,
    parity: Parity,
    dry_run: bool,
    summary: Summary,
    preserve_symlinks: bool,
) -> None:
    destination = dest_root / relative
    if preserve_symlinks and source.is_symlink():
        _link_symlink(
            source=source,
            destination=destination,
            relative=relative,
            parity=parity,
            dry_run=dry_run,
            summary=summary,
        )
    else:
        _link_hardlink(
            source=source,
            destination=destination,
            relative=relative,
            parity=parity,
            dry_run=dry_run,
            summary=summary,
        )


def mirror_tree_with_hardlinks(
    source: Path,
    dest: Path,
    parity: Parity,
    dry_run: bool,
    summary: Summary,
    *,
    preserve_symlinks: bool = False,
    follow_symlinks: bool = True,
) -> None:
    """One-way mirror from `source` into `dest` using hardlinks."""

    for directory in iter_dirs_streaming(source):
        relative = safe_relative_to(directory, source)
        if relative is None or relative == Path('.'):
            continue
        _ensure_dir_for(relative, source, dest, dry_run=dry_run, summary=summary)

    for file_path in iter_files_streaming(source, follow_symlinks=follow_symlinks):
        relative = safe_relative_to(file_path, source)
        if relative is None:
            continue
        link_file(
            source=file_path,
            dest_root=dest,
            relative=relative,
            parity=parity,
            dry_run=dry_run,
            summary=summary,
            preserve_symlinks=preserve_symlinks,
        )

__all__ = [
    "IN_PROGRESS",
    "preflight_or_raise",
    "ensure_dest_root",
    "mirror_tree_with_hardlinks",
    "link_file",
]
