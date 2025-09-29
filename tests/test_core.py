import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from flexlinkdirectory.core import mirror_tree_with_hardlinks
from flexlinkdirectory.sync import sync_missing_files
from flexlinkdirectory.util import Parity, Summary


def test_mirror_creates_hardlinks(tmp_path: Path) -> None:
    source = tmp_path / "source"
    dest = tmp_path / "dest"
    source.mkdir()
    dest.mkdir()

    (source / "file.txt").write_text("data", encoding="utf-8")

    parity = Parity(dest / ".flexlink_parity")
    summary = Summary()

    mirror_tree_with_hardlinks(source, dest, parity, dry_run=False, summary=summary)

    mirrored = dest / "file.txt"
    assert mirrored.exists()
    assert os.path.samefile(source / "file.txt", mirrored)
    assert summary.hardlinks_made == 1


def test_sync_creates_missing_entries(tmp_path: Path) -> None:
    source = tmp_path / "source"
    dest = tmp_path / "dest"
    source.mkdir()
    dest.mkdir()

    (source / "only_in_source.txt").write_text("src", encoding="utf-8")
    (dest / "only_in_dest.txt").write_text("dest", encoding="utf-8")
    (dest / "newdir").mkdir()

    parity = Parity(dest / ".flexlink_parity")
    summary = Summary()

    sync_missing_files(source, dest, parity, dry_run=False, summary=summary)

    mirrored_from_source = dest / "only_in_source.txt"
    mirrored_from_dest = source / "only_in_dest.txt"

    assert mirrored_from_source.exists()
    assert mirrored_from_dest.exists()
    assert os.path.samefile(source / "only_in_source.txt", mirrored_from_source)
    assert os.path.samefile(dest / "only_in_dest.txt", mirrored_from_dest)
    assert (source / "newdir").is_dir()
