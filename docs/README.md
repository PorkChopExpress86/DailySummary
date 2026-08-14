# DailySummary docs

This folder contains reference documentation that used to live at the repository root.

## Files

- [`GEMINI.md`](./GEMINI.md) — legacy project guidance and workflow notes.
- [`OPTIMIZATION.md`](./OPTIMIZATION.md) — optimization rationale and performance notes.
- [`python-runtime.md`](./python-runtime.md) — Python runtime workflow, commands, and systemd notes.
- [`SCHOOL_CAFE_API.md`](./SCHOOL_CAFE_API.md) — SchoolCafé weekly menu API documentation and implementation guide.
- [`systemd-timer.md`](./systemd-timer.md) — intended timer behavior and send-gate expectations.
- [`systemd-user-unit-paths.md`](./systemd-user-unit-paths.md) — installed user unit paths and sync expectations.

- `../scripts/sync_systemd_units.py` — installs repo Python systemd unit files into `~/.config/systemd/user/`.
