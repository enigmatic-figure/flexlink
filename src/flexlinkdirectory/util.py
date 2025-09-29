from __future__ import annotations

import json
import logging
import os
import stat as _stat
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, Optional, TypeVar, Union

logger = logging.getLogger("flexlinkdirectory.util")

T = TypeVar("T")

LINK_LIMIT_WARNING = 1023


class FlexlinkError(Exception):
    """Base error for flexlinkdirectory operations."""


@dataclass
class Summary:
    """Simple counters collected during operations."""

    created_dirs: int = 0
    hardlinks_made: int = 0
    symlinks_made: int = 0
    skipped_conflicts: int = 0
    skipped_existing: int = 0
    skipped_non_regular: int = 0
    errors: int = 0

    def bump(self, field: str, amount: int = 1) -> None:
        if not hasattr(self, field):
            raise AttributeError(f"Unknown summary field: {field}")
        current = getattr(self, field)
        setattr(self, field, current + amount)

    def as_dict(self) -> dict[str, int]:
        return {
            "created_dirs": self.created_dirs,
            "hardlinks_made": self.hardlinks_made,
            "symlinks_made": self.symlinks_made,
            "skipped_conflicts": self.skipped_conflicts,
            "skipped_existing": self.skipped_existing,
            "skipped_non_regular": self.skipped_non_regular,
            "errors": self.errors,
        }


class Parity:
    """Persist conflict diagnostics under the destination parity directory."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._conflicts_file = self.root / "conflicts.ndjson"
        self._lock = threading.Lock()

    def record_conflict(
        self,
        *,
        rel_path: Union[Path, str],
        reason: str,
        source: Path,
        destination: Path,
    ) -> None:
        payload = {
            "timestamp": time.time(),
            "relative_path": str(rel_path),
            "reason": reason,
            "source": str(source),
            "destination": str(destination),
        }
        with self._lock:
            self._conflicts_file.parent.mkdir(parents=True, exist_ok=True)
            with self._conflicts_file.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(payload, ensure_ascii=True) + "\n")
        logger.warning("Conflict at %s: %s", payload["relative_path"], reason)


def configure_logging(verbose: bool = False) -> None:
    """Configure a shared logger hierarchy for the CLI and library."""

    level = logging.DEBUG if verbose else logging.INFO
    root_logger = logging.getLogger("flexlinkdirectory")
    root_logger.setLevel(level)
    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        root_logger.addHandler(handler)
    logging.getLogger("watchdog").setLevel(logging.WARNING)


def is_windows() -> bool:
    return os.name == "nt"


def retry(
    action: Callable[[], T],
    *,
    attempts: int = 4,
    base_delay: float = 0.1,
    backoff: float = 2.0,
    exceptions: tuple[type[BaseException], ...] = (OSError,),
    log: Optional[logging.Logger] = logger,
) -> T:
    """Retry `action` a few times to ride out transient OS errors."""

    last_error: Optional[BaseException] = None
    for attempt in range(1, attempts + 1):
        try:
            return action()
        except exceptions as exc:  # type: ignore[misc]
            last_error = exc
            if attempt == attempts:
                raise
            delay = min(base_delay * (backoff ** (attempt - 1)), 2.0)
            if log is not None:
                log.debug("Retry %s/%s for %s due to %s", attempt, attempts, action, exc)
            time.sleep(delay)
    assert last_error is not None
    raise last_error


def ensure_directory(path: Path, *, mode: int | None = None, dry_run: bool = False) -> None:
    if path.exists():
        return
    if dry_run:
        logger.info("Would create directory %s", path)
        return
    path.mkdir(parents=True, exist_ok=True)
    if mode is not None:
        try:
            os.chmod(path, mode)
        except OSError as exc:
            logger.debug("Unable to apply mode %o to %s: %s", mode, path, exc)


def directory_mode(path: Path) -> int | None:
    try:
        return _stat.S_IMODE(path.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return None


def hardlink(src: Path, dest: Path) -> None:
    os.link(str(src), str(dest))


def symlink(target: Union[str, Path], dest: Path, *, target_is_directory: Optional[bool] = None) -> None:
    if target_is_directory is None and isinstance(target, Path):
        try:
            target_is_directory = target.is_dir()
        except OSError:
            target_is_directory = False
    if target_is_directory is None:
        target_is_directory = False
    os.symlink(str(target), str(dest), target_is_directory=target_is_directory)


def safe_samefile(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.debug("samefile failed for %s and %s: %s", a, b, exc)
        return False


def safe_relative_to(path: Path, root: Path) -> Optional[Path]:
    try:
        return path.relative_to(root)
    except ValueError:
        logger.debug("Unable to compute relative path for %s against %s", path, root)
        return None


def iter_dirs_streaming(root: Path) -> Iterator[Path]:
    for dirpath, _, _ in os.walk(root, followlinks=False):
        yield Path(dirpath)


def iter_files_streaming(root: Path, *, follow_symlinks: bool = False) -> Iterator[Path]:
    for dirpath, _, filenames in os.walk(root, followlinks=follow_symlinks):
        base = Path(dirpath)
        for name in filenames:
            yield base / name


def same_device(source: Path, dest: Path) -> bool:
    try:
        src_dev = source.stat().st_dev
    except FileNotFoundError as exc:
        raise FlexlinkError(f"Source directory does not exist: {source}") from exc

    for candidate in (dest, *dest.parents):
        if candidate.exists():
            try:
                dest_dev = candidate.stat().st_dev
            except OSError as exc:
                logger.debug("stat failed for %s: %s", candidate, exc)
                continue
            return src_dev == dest_dev
    return True


def supports_hardlinks(path: Path) -> bool:
    probe_dir: Optional[Path] = None
    if path.exists() and path.is_dir():
        probe_dir = path
    else:
        for parent in path.parents:
            if parent.exists() and parent.is_dir():
                probe_dir = parent
                break
    if probe_dir is None:
        logger.debug("Unable to locate existing directory to probe for %s", path)
        return False

    test_file = probe_dir / f".flexlink_probe_{os.getpid()}_{time.time_ns()}"
    test_link = test_file.with_suffix(test_file.suffix + ".link")
    try:
        test_file.touch(exist_ok=True)
        os.link(test_file, test_link)
        return True
    except OSError as exc:
        logger.debug("Hardlink probe failed in %s: %s", probe_dir, exc)
        return False
    finally:
        for candidate in (test_link, test_file):
            try:
                candidate.unlink()
            except FileNotFoundError:
                continue
            except OSError as exc:
                logger.debug("Unable to clean up probe file %s: %s", candidate, exc)


def is_regular_file(path: Path, *, follow_symlinks: bool = False) -> bool:
    try:
        stat_func = os.stat if follow_symlinks else os.lstat
        stat_result = stat_func(path)
    except (FileNotFoundError, OSError):
        return False
    return _stat.S_ISREG(stat_result.st_mode)


def current_link_count(path: Path) -> int:
    try:
        return os.lstat(path).st_nlink
    except FileNotFoundError:
        return 0


def link_count_near_limit(path: Path) -> bool:
    return current_link_count(path) >= LINK_LIMIT_WARNING


__all__ = [
    "FlexlinkError",
    "Summary",
    "Parity",
    "configure_logging",
    "is_windows",
    "retry",
    "ensure_directory",
    "directory_mode",
    "hardlink",
    "symlink",
    "safe_samefile",
    "safe_relative_to",
    "iter_dirs_streaming",
    "iter_files_streaming",
    "same_device",
    "supports_hardlinks",
    "is_regular_file",
    "current_link_count",
    "link_count_near_limit",
    "LINK_LIMIT_WARNING",
]
