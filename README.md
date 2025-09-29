# flexlinkdirectory

flexlinkdirectory creates hardlinked mirrors of directory trees and keeps them synchronized without ever deleting user data. It runs on Windows and Linux filesystems that support hardlinks and puts guardrails first: dry-runs, cross-volume checks, parity logging, and conflict reporting.

## Why hardlinks?

Hardlinks give two (or more) paths a shared inode, so updates through either path are instantly visible everywhere without extra disk usage. The catch: the paths must live on the same filesystem device. flexlinkdirectory verifies this for you up-front and refuses cross-volume syncs.

## Install

```bash
# from PyPI (recommended)
pipx install flexlinkdirectory

# or inside a virtual environment
pip install flexlinkdirectory

# local development install
git clone https://github.com/enigmatic-figure/flexlink.git
cd flexlink
pip install -e .[dev]
```

> Windows users: Developer Mode or administrative rights are required to create symlinks. Hardlinks work for standard users on NTFS volumes.

## Quick start

```bash
# Preview a mirror without touching the filesystem
flexlinkdirectory --dry-run create /data/source /data/mirror

# Create the mirror with hardlinks
flexlinkdirectory create /data/source /data/mirror

# Reconcile both trees later (never deletes)
flexlinkdirectory sync /data/source /data/mirror

# Optional: keep both trees in sync while you work
flexlinkdirectory watchdog /data/source /data/mirror
```

On Windows PowerShell:

```powershell
flexlinkdirectory --dry-run create C:\Projects\src C:\Backups\src-mirror
```

## Safety features

- **Dry-run first** - use `--dry-run` on any command to see the plan.
- **Cross-volume protection** - aborts when source and destination live on different devices.
- **Parity logging** - detailed NDJSON entries in `.flexlink_parity/` when conflicts occur.
- **No deletes, ever** - conflicts are logged for manual resolution.
- **Link-count guardrail** - warns if a file would exceed the NTFS hardlink limit (~1024 names).
- **Configurable symlinks** - default resolves to hardlink the target; `--preserve-symlinks` keeps symbolic links intact.
- **Backoff-aware retries** - transient filesystem errors (e.g., antivirus locks) are retried automatically.

## Parity directory

Each destination (or `--parity-dir`) receives a `.flexlink_parity/` folder containing:

- `conflicts.ndjson` - one JSON object per skipped path with timestamp and reason.
- Space for future tooling (e.g., conflict resolution helpers).

Treat this directory as append-only metadata. The sync routine automatically ignores it to avoid feedback loops.

## CLI reference

`flexlinkdirectory [OPTIONS] COMMAND SOURCE DEST`

Commands:

- `create` - builds a new mirror beneath `DEST`, prompting to start the watcher.
- `sync` - adds missing files/dirs in both directions with hardlinks, respecting parity logs.
- `watchdog` - two-way observer that mirrors new files nearly instantly.

Global options:

- `--dry-run` - preview actions.
- `--parity-dir PATH` - override parity location.
- `--preserve-symlinks` - keep symlinks instead of resolving to their targets.
- `--verbose` - emit debug logging.
- `--yes / -y` - auto-confirm prompts.

See `flexlinkdirectory COMMAND --help` for detailed usage.

## Development

```bash
pip install -e .[dev]
pytest
```

Useful commands:

- `python -m flexlinkdirectory --help`
- `ruff check src tests` (optional if you enable linting)

Pull requests should include tests for new behavior. The suite uses temporary directories and real hardlinks, so it will skip gracefully on filesystems without hardlink support.

## License

MIT - Finn. See [LICENSE](LICENSE).

## Security

Report security issues privately via the address in [SECURITY.md](SECURITY.md). Please do not file public issues for potential vulnerabilities.

