# AGENTS.md

This repository is a Bash automation project that builds and sends a daily Telegram briefing using RSS sources, SchoolCafe, weather/pollen data, and Ollama summaries.

## Fast start for agents

- Run tests: `./tests/test_daily_summary.sh`
- Run Bash main script manually: `./scripts/bash/daily_summary.sh`
- Run Bash weekly test + Telegram report wrapper: `./scripts/bash/run_tests_and_report.sh`
- Run Python main script manually: `./scripts/daily_summary_py.sh --dry-run`

## Required runtime configuration

- `.env` at repo root is required by Bash scripts under `scripts/bash/` and Python wrappers under `scripts/`.
- Common required variables include:
  - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
  - `OLLAMA_MODEL_NAME`
  - `SCHOOL_CAFE_ID`, `SCHOOL_SERVING_LINE`, `SCHOOL_MEAL_TYPE`
  - `USER_ZIP_CODE`
- Never print or commit secrets from `.env`.

## Project map

- `scripts/bash/daily_summary.sh` — legacy Bash orchestration and core functions.
- `tests/test_daily_summary.sh` — Bash test harness with mocked `curl/date/sleep`.
- `scripts/bash/run_tests_and_report.sh` — legacy Bash test report wrapper.
- `src/dailysummary/` — Python rewrite package and pipeline.
- `ops/systemd/bash/` — Bash user-systemd units in repo.
- `ops/systemd/` — Python user-systemd unit drafts.
- `history.json` — generated log/benchmark history.

## Code conventions to preserve

- Keep Bash style consistent: `[[ ... ]]`, `$(...)`, quote variable expansions.
- Prefer `local` variables inside functions.
- Use `jq` for JSON construction/parsing.
- Preserve Telegram HTML safety behavior (`escape_html_text`, sanitization paths).
- Keep deterministic section ordering through `REPORT_ORDER` and `add_to_buffer`.

## Operational gotchas

- Script waits until `05:45` in `flush_buffer` unless `FORCE_FLUSH=true`.
- Timer/service behavior should stay aligned with docs and installed user units.
- Tests mock external integrations; avoid adding test logic that depends on live network.

## Reference docs (link, don’t duplicate)

- Runtime and architecture notes: [`docs/GEMINI.md`](./docs/GEMINI.md)
- Timer behavior: [`docs/systemd-timer.md`](./docs/systemd-timer.md)
- Installed user unit paths and sync expectations: [`docs/systemd-user-unit-paths.md`](./docs/systemd-user-unit-paths.md)
- Optimization rationale: [`docs/OPTIMIZATION.md`](./docs/OPTIMIZATION.md)
- Existing project skill: [`skills/daily-summary-manager/SKILL.md`](./skills/daily-summary-manager/SKILL.md)
