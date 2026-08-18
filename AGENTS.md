# AGENTS.md

This repository is a Python automation project that builds and sends a daily Telegram briefing using RSS sources, SchoolCafe, weather/pollen data, and Antigravity (`agy`) CLI summaries.

## Fast start for agents

- Install/update dev environment: `python3 -m venv .venv && .venv/bin/python -m pip install -e .[dev]`
- Run tests: `.venv/bin/python -m pytest tests/python`
- Preview the daily briefing: `.venv/bin/daily-summary --dry-run`
- Run the weekly test report dry-run: `.venv/bin/daily-summary-test-report --dry-run tests/python`

## Required runtime configuration

- `.env` at repo root is required by the Python CLI entrypoints.
- Common required variables include:
  - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
  - `SCHOOL_CAFE_ID`, `SCHOOL_SERVING_LINE`, `SCHOOL_MEAL_TYPE`
  - `USER_ZIP_CODE`
- News/test summaries call the Antigravity CLI (`agy`), which must be installed and
  authenticated for the user that runs the briefing. Model selection is optional via
  `AGY_MODEL`, `AGY_MARKET_MODEL`, and `AGY_TIMEOUT` (see `.env.example`).
- Never print or commit secrets from `.env`.

## Project map

- `src/dailysummary/` — Python package and report pipeline.
- `tests/python/` — pytest coverage with mocked integrations.
- `ops/systemd/` — Python user-systemd units.
- `scripts/sync_systemd_units.py` — installs repo systemd units into the user unit directory.
- `history.json` — generated log/benchmark history.

## Code conventions to preserve

- Keep Python style typed, explicit, and testable; prefer small service functions under `src/dailysummary/services/`.
- Use `httpx` for HTTP integrations and `pytest` for tests.
- Preserve Telegram HTML safety behavior (`escape_html_text`, sanitization paths).
- Keep deterministic section ordering through the briefing table (`default_briefing_table` in `briefing.py`).

## Operational gotchas

- The pipeline waits until `05:45` in `BriefingPublisher.wait_until_schedule` unless `FORCE_FLUSH=true`.
- Timer/service behavior should stay aligned with docs and installed user units.
- Tests mock external integrations; avoid adding test logic that depends on live network.

## Reference docs (link, don’t duplicate)

- Runtime and architecture notes: [`docs/GEMINI.md`](./docs/GEMINI.md)
- Timer behavior: [`docs/systemd-timer.md`](./docs/systemd-timer.md)
- Installed user unit paths and sync expectations: [`docs/systemd-user-unit-paths.md`](./docs/systemd-user-unit-paths.md)
- Optimization rationale: [`docs/OPTIMIZATION.md`](./docs/OPTIMIZATION.md)
- Existing project skill: [`skills/daily-summary-manager/SKILL.md`](./skills/daily-summary-manager/SKILL.md)
