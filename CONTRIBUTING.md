# Contributing

Thanks for your interest in flexlinkdirectory! Issues, discussions, and pull requests are all welcome.

## Local development

1. Fork and clone the repository.
2. Create an environment and install the project with dev extras:
   - `pip install -e .[dev]`
   - or `uv sync` if you prefer `uv`.
3. Run the test suite with `pytest` before submitting changes.
4. Optional: run `ruff check src tests` to catch common style issues.

## Pull request checklist

- Preserve the safety guarantees: no delete paths, cross-volume guardrails, and parity logging must stay intact.
- Include or update tests that cover new behavior or bug fixes.
- Update the CLI help, README, or docstrings when user-facing behavior changes.
- Keep changes focused; open a separate issue for discussions about larger refactors.

## Reporting bugs

File an issue describing the repro steps, operating system, Python version, and whether symlinks or non-NTFS filesystems are involved. Attach the relevant parity log entries if possible.

## Security disclosures

Please follow the process described in [SECURITY.md](SECURITY.md) for anything that could lead to data loss or integrity issues.
