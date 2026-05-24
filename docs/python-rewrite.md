# Python rewrite workflow

This branch introduces a Python implementation of DailySummary while keeping the Bash implementation as the live reference and rollback path.

## Current status

- Dedicated branch: `feat/python-rewrite`
- Local environment: `.venv`
- Python package root: `src/dailysummary/`
- Parity modules implemented:
  - config loading
  - HTML sanitization helpers
  - RSS parsing and round-robin merging
  - weather lookup and fallback behavior
  - cross-section dedupe helpers
  - Telegram message delivery wrapper
  - Ollama payload construction and response cleanup
  - SchoolCafe menu fetching/formatting
  - pollen feed parsing
  - JSON history and benchmark logging
  - full report pipeline with dry-run support
- Pytest suite added under `tests/python/`
- Optional Python systemd unit drafts added under `ops/systemd/`

## Local development

Create or reuse the virtual environment and install dev dependencies:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e .[dev]
```

Run the Python tests:

```bash
pytest
```

Validate environment configuration without running the full pipeline:

```bash
daily-summary-py --validate-config
```

Build the report without sending Telegram messages or writing history:

```bash
daily-summary-py --dry-run
```

Run Python tests and print the weekly test report instead of sending it:

```bash
daily-summary-test-report-py --dry-run tests/python
```

Wrapper scripts are available for systemd or manual use:

```bash
./scripts/daily_summary_py.sh --dry-run
./scripts/run_tests_and_report_py.sh --dry-run tests/python
```

## Optional systemd units

Draft Python units live under `ops/systemd/`:

- `daily-summary-python.service`
- `daily-summary-python.timer`
- `daily-summary-python-tests.service`
- `daily-summary-python-tests.timer`

These are intentionally separate from the Bash units so the Python rewrite can be tested side-by-side before cutover.

## Verified commands

The following checks have passed on this branch:

```bash
pytest
daily-summary-py --help
daily-summary-test-report-py --help
daily-summary-test-report-py --dry-run tests/python
./tests/test_daily_summary.sh
```

## Repository layout notes

- Bash runtime scripts now live under `scripts/bash/`.
- Bash systemd unit files now live under `ops/systemd/bash/`.
- Python wrapper scripts live under `scripts/`.
- Python systemd unit drafts live under `ops/systemd/`.

## Next implementation targets

1. Run a live `daily-summary-py --dry-run` when Ollama and network APIs are available.
2. Compare one live dry-run output against the Bash output for formatting polish.
3. If accepted, install the Python systemd units with `./scripts/sync_systemd_units.sh python` or repoint the existing Bash service.
4. Keep Bash units available until the Python service has completed several successful scheduled runs.
