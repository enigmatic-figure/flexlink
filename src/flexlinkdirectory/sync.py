from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from .core import link_file
from .util import (
    Parity,
    Summary,
    directory_mode,
    ensure_directory,
    iter_dirs_streaming,
    iter_files_streaming,
    safe_relative_to,
)

logger = logging.getLogger("flexlinkdirectory.sync")


def _should_skip(path: Path, skip_root: Optional[Path]) -> bool:
    if skip_root is None:
        return False
    try:
        path.relative_to(skip_root)
    except ValueError:
        return False
    return True


def _sync_directories(
    *,
    source_root: Path,
    dest_root: Path,
    skip_root: Optional[Path],
    dry_run: bool,
    summary: Summary,
) -> None:
    for directory in iter_dirs_streaming(source_root):
        if _should_skip(directory, skip_root):
            continue
        relative = safe_relative_to(directory, source_root)
        if relative is None or relative == Path('.'):
            continue
        dest_dir = dest_root / relative
        if dest_dir.exists():
            continue
        mode = directory_mode(directory)
        ensure_directory(dest_dir, mode=mode, dry_run=dry_run)
        summary.bump("created_dirs")


def _sync_files(
    *,
    source_root: Path,
    dest_root: Path,
    parity: Parity,
    skip_root: Optional[Path],
    dry_run: bool,
    summary: Summary,
    preserve_symlinks: bool,
    follow_symlinks: bool,
) -> None:
    for file_path in iter_files_streaming(source_root, follow_symlinks=follow_symlinks):
        if _should_skip(file_path, skip_root):
            continue
        relative = safe_relative_to(file_path, source_root)
        if relative is None:
            continue
        link_file(
            source=file_path,
            dest_root=dest_root,
            relative=relative,
            parity=parity,
            dry_run=dry_run,
            summary=summary,
            preserve_symlinks=preserve_symlinks,
        )


def _parity_root_within(root: Path, parity: Parity) -> Optional[Path]:
    try:
        parity.root.relative_to(root)
    except ValueError:
        return None
    return parity.root


def sync_missing_files(
    source: Path,
    dest: Path,
    parity: Parity,
    dry_run: bool,
    summary: Summary,
    *,
    preserve_symlinks: bool = False,
    follow_symlinks: bool = True,
) -> None:
    """Synchronise missing directories and files in both directions."""

    parity_within_dest = _parity_root_within(dest, parity)

    _sync_directories(
        source_root=source,
        dest_root=dest,
        skip_root=None,
        dry_run=dry_run,
        summary=summary,
    )
    _sync_directories(
        source_root=dest,
        dest_root=source,
        skip_root=parity_within_dest,
        dry_run=dry_run,
        summary=summary,
    )

    _sync_files(
        source_root=source,
        dest_root=dest,
        parity=parity,
        skip_root=None,
        dry_run=dry_run,
        summary=summary,
        preserve_symlinks=preserve_symlinks,
        follow_symlinks=follow_symlinks,
    )
    _sync_files(
        source_root=dest,
        dest_root=source,
        parity=parity,
        skip_root=parity_within_dest,
        dry_run=dry_run,
        summary=summary,
        preserve_symlinks=preserve_symlinks,
        follow_symlinks=follow_symlinks,
    )

__all__ = ["sync_missing_files"]
