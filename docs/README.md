# DailySummary docs

This folder contains reference documentation that used to live at the repository root.

## Files

- [`GEMINI.md`](./GEMINI.md) — legacy project guidance and workflow notes.
- [`OPTIMIZATION.md`](./OPTIMIZATION.md) — optimization rationale and performance notes.
- [`python-rewrite.md`](./python-rewrite.md) — Python rewrite workflow, commands, and systemd notes.
- [`systemd-timer.md`](./systemd-timer.md) — intended timer behavior and send-gate expectations.
- [`systemd-user-unit-paths.md`](./systemd-user-unit-paths.md) — installed user unit paths and sync expectations.

- `../scripts/sync_systemd_units.sh` — installs repo systemd unit files into `~/.config/systemd/user/` for Bash or Python runtimes.
