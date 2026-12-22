# Python runtime workflow

DailySummary is now a Python-only automation project. The legacy Bash runtime, Bash tests, Bash wrappers, and Bash systemd units have been removed.

## Local development

Create or reuse the virtual environment and install dev dependencies:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .[dev]
```

Run the Python tests:

```bash
.venv/bin/python -m pytest tests/python
```

Validate environment configuration without running the full pipeline:

```bash
.venv/bin/daily-summary --validate-config
```

Build the report without sending Telegram messages or writing history:

```bash
.venv/bin/daily-summary --dry-run
```

Run Python tests and print the weekly test report instead of sending it:

```bash
.venv/bin/daily-summary-test-report --dry-run tests/python
```

## Systemd units

Canonical user-systemd units live under `ops/systemd/`:

- `daily-summary.service`
- `daily-summary.timer`
- `daily-summary-tests.service`
- `daily-summary-tests.timer`
- `daily-summary-model-check.service`
- `daily-summary-model-check.timer`

Install and restart the user timers with:

```bash
.venv/bin/python scripts/sync_systemd_units.py
```

The service units call the Python console scripts directly from `.venv/bin/`, so run the editable install command above before syncing units.

## Verified commands

The expected validation set is:

```bash
.venv/bin/python -m pytest tests/python
.venv/bin/daily-summary --help
.venv/bin/daily-summary-test-report --help
.venv/bin/daily-summary-test-report --dry-run tests/python
.venv/bin/daily-summary --dry-run
```
