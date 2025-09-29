from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Optional

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from .core import link_file
from .util import Parity, Summary, directory_mode, ensure_directory, safe_relative_to

logger = logging.getLogger("flexlinkdirectory.watcher")


class MirrorEventHandler(FileSystemEventHandler):
    def __init__(
        self,
        *,
        source_root: Path,
        dest_root: Path,
        parity: Parity,
        dry_run: bool,
        preserve_symlinks: bool,
        skip_root: Optional[Path] = None,
    ) -> None:
        super().__init__()
        self.source_root = source_root
        self.dest_root = dest_root
        self.parity = parity
        self.dry_run = dry_run
        self.preserve_symlinks = preserve_symlinks
        self.skip_root = skip_root
        self.summary = Summary()

    def _should_skip(self, path: Path) -> bool:
        if self.skip_root is None:
            return False
        try:
            path.relative_to(self.skip_root)
        except ValueError:
            return False
        return True

    def _relative(self, path: Path) -> Optional[Path]:
        relative = safe_relative_to(path, self.source_root)
        if relative is None:
            logger.debug(
                "Watcher skipping path outside root: path=%s, root=%s", path, self.source_root
            )
            return None
        return relative

    def _mirror_directory(self, path: Path) -> None:
        relative = self._relative(path)
        if relative is None or not relative:
            return
        dest_dir = self.dest_root / relative
        if dest_dir.exists() or self._should_skip(path):
            return
        mode = directory_mode(path)
        ensure_directory(dest_dir, mode=mode, dry_run=self.dry_run)
        self.summary.bump("created_dirs")

    def _mirror_file(self, path: Path) -> None:
        if self._should_skip(path):
            return
        if not path.exists():
            return
        relative = self._relative(path)
        if relative is None:
            return
        link_file(
            source=path,
            dest_root=self.dest_root,
            relative=relative,
            parity=self.parity,
            dry_run=self.dry_run,
            summary=self.summary,
            preserve_symlinks=self.preserve_symlinks,
        )

    def on_created(self, event: FileSystemEvent) -> None:
        path = Path(event.src_path)
        if event.is_directory:
            self._mirror_directory(path)
        else:
            self._mirror_file(path)

    def on_moved(self, event: FileSystemEvent) -> None:
        dest_path = Path(event.dest_path)
        if event.is_directory:
            self._mirror_directory(dest_path)
        else:
            self._mirror_file(dest_path)


def start_bidirectional_watch(
    source: Path,
    dest: Path,
    parity: Parity,
    dry_run: bool,
    *,
    preserve_symlinks: bool = False,
) -> None:
    """Start watchdog observers for both source -> dest and dest -> source."""

    observers: list[Observer] = []

    def parity_within(root: Path) -> Optional[Path]:
        try:
            parity.root.relative_to(root)
        except ValueError:
            return None
        return parity.root

    handlers = [
        MirrorEventHandler(
            source_root=source,
            dest_root=dest,
            parity=parity,
            dry_run=dry_run,
            preserve_symlinks=preserve_symlinks,
            skip_root=None,
        ),
        MirrorEventHandler(
            source_root=dest,
            dest_root=source,
            parity=parity,
            dry_run=dry_run,
            preserve_symlinks=preserve_symlinks,
            skip_root=parity_within(dest),
        ),
    ]

    for handler in handlers:
        observer = Observer()
        observer.schedule(handler, str(handler.source_root), recursive=True)
        observer.start()
        observers.append(observer)
        logger.debug("Started watcher for %s -> %s", handler.source_root, handler.dest_root)

    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        logger.info("Stopping watchers...")
    finally:
        for observer in observers:
            observer.stop()
        for observer in observers:
            observer.join()

__all__ = ["start_bidirectional_watch"]
