# DailySummary — AI Assistant Guide

Read these first: [MEMORY.md](MEMORY.md) (decisions/history), [ERRORS.md](ERRORS.md) (known pitfalls), [AGENTS.md](AGENTS.md) (fast-start and conventions).

## Commands

```bash
# Setup
python3 -m venv .venv && .venv/bin/python -m pip install -e .[dev]

# Tests
.venv/bin/python -m pytest tests/python

# Preview briefing (no Telegram, no history write)
.venv/bin/daily-summary --dry-run

# Preview with a specific date
.venv/bin/daily-summary --dry-run --date 2026-06-14

# Validate env config only
.venv/bin/daily-summary --validate-config

# Weekly test report dry-run
.venv/bin/daily-summary-test-report --dry-run tests/python

# Sync systemd units after editing ops/systemd/ (then reload)
.venv/bin/python scripts/sync_systemd_units.py && systemctl --user daemon-reload
```

## Architecture

```
src/dailysummary/
  cli.py              — argparse entrypoint → DailySummaryPipeline.run()
  config.py           — AppConfig (frozen dataclass, loaded from .env)
  constants.py        — RSS feed URLs, section titles, step names
  models.py           — RSSRecord dataclass
  pipeline.py         — DailySummaryPipeline: fetch → rank → dedupe → summarize → send
  test_report.py      — run pytest, summarize output via agy, send to Telegram
  formatting/html.py  — escape_html_text, sanitize_summary_text (single sanitize rule)
  services/
    antigravity.py    — AntigravitySummarizer (agy CLI subprocess), prompt builders
    dedupe.py         — cross-section story deduplication
    history.py        — JSON log + benchmark writing (30-day retention)
    pollen.py         — HoustonPollen RSS scraper
    rss.py            — RSS fetch + impactful-record ranking/selection
    schoolcafe.py     — SchoolCafe lunch menu API
    telegram.py       — Telegram Bot API sender (HTML parse mode)
    weather.py        — Weather.gov forecast (wttr.in fallback)
```

**Data flow:** RSS feeds fetched in parallel threads → `select_impactful_records` ranks and dedupes per-section → global cross-section dedupe → `summarize_records` calls `agy` CLI → `format_news_with_links` renders Telegram HTML → `flush_buffer` waits until 05:45 then sends.

**Summarization:** Two `agy` models run concurrently per news cycle:
- `Gemini 3.5 Flash (Low)` — per-item summaries (fast, ~4s, returns exactly N lines in order)
- `Gemini 3.1 Pro (Low)` — dedicated S&P 500 market assessment (directional bias + driver + risk + what to watch)

**Section order** is deterministic: School Menu → Weather & Allergy → US News → Global News → Market Update → Hacker News → S&P 500 Deep-Dive. Controlled by `SECTION_TITLES` in `constants.py` and `ReportBuffer`.

**Injection points for testing:** `DailySummaryPipeline` accepts `summarizer=` and `market_summarizer=` callables — pass fakes in tests, no HTTP required.

## Gotchas

- **`agy` must be on PATH.** The systemd units set `Environment=PATH=%h/.local/bin:…` to ensure this. Without it `agy` raises `OSError`, returns `""`, and the briefing degrades silently. The `AntigravitySummarizer` logs to stderr on failure — check the journal.
- **`AGY_BIN` for absolute path.** Set `AGY_BIN=/home/youruser/.local/bin/agy` in `.env` as an alternative to PATH if needed.
- **`agy` auth is `$HOME`-dependent.** The CLI authenticates from files under `$HOME`. Systemd user services inherit the correct `HOME`, so auth works without extra env vars.
- **Flush waits until 05:45.** `flush_buffer` blocks until `HH:MM >= 05:45` unless `FORCE_FLUSH=true`. Always use `--dry-run` or set `FORCE_FLUSH=true` for manual testing.
- **Single sanitize per string.** `sanitize_summary_text` HTML-escapes then unescapes `<b>`. Calling it twice double-escapes `&`. Apply exactly once per output string.
- **`OLLAMA_MODEL_NAME` is gone.** Replaced by `AGY_MODEL` / `AGY_MARKET_MODEL`. Remove from `.env` if upgrading from an older checkout.
- **Sync units after editing `ops/systemd/`.** Changes there don't take effect until `sync_systemd_units.py` + `daemon-reload`.
- **`python` not `python3`.** The venv uses `.venv/bin/python`; bare `python` is not on PATH.
