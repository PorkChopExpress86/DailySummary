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
  briefing.py         — default_briefing_table (what ships, in what order) + BriefingComposer
  config.py           — AppConfig (frozen dataclass, loaded from .env)
  constants.py        — RSS feed URLs
  models.py           — domain dataclasses (RSSRecord, BriefingEntry, NewsSection, SectionPayload, …)
  pipeline.py         — DailySummaryPipeline: composition root, wires engines → composer → publisher
  publisher.py        — BriefingPublisher (schedule gate, pacing) + BriefingJournal (atomic history)
  summarizer.py       — BriefingSummarizer, OutputValidator, AntigravityBackend (agy CLI subprocess)
  test_report.py      — run pytest, summarize output via agy, send to Telegram
  formatting/html.py  — escape_html_text, sanitize_summary_text (single sanitize rule)
  services/
    dedupe.py         — cross-section story deduplication
    environmental.py  — EnvironmentalEngine: Weather.gov (wttr.in fallback) + pollen.com allergy
    news_engine.py    — NewsSectionEngine: fetch → score → dedupe → summarize → render
    rss.py            — RSS fetch + impactful-record ranking/selection
    schoolcafe.py     — SchoolCafe lunch menu API
    telegram.py       — Telegram Bot API sender (HTML parse mode)
```

**Data flow:** `BriefingComposer.compose` walks the briefing table — school menu, then weather & allergy, then one batched news call → `NewsSectionEngine` fetches feeds in parallel threads → `select_impactful_records` ranks and dedupes per-section → global cross-section dedupe → `BriefingSummarizer.summarize_stories` calls `agy` → each `StorySummary` carries its rendered Telegram HTML → `BriefingPublisher.publish` waits until 05:45, sends, and commits history atomically.

**Summarization:** Both `agy` calls use `Gemini 3.7 Flash (Medium)`, and both go through `BriefingSummarizer`:
- `backend` — per-item article summaries (returns exactly N lines in order)
- `market_backend` — dedicated S&P 500 market assessment (directional bias + driver + risk + what to watch)

**Section order** is deterministic: School Menu → Weather & Allergy → US News → Global News → Market Update → Hacker News → S&P 500 Deep-Dive → S&P 500 Market Outlook. It comes from one place — `default_briefing_table` in `briefing.py`. Adding, reordering or renaming a section means editing that table and nothing else; the benchmark's step ordering is derived from it.

**Injection points for testing:** `DailySummaryPipeline` accepts `summarizer=` — one `BriefingSummarizer`. In tests, build it over a fake `SummarizerBackend` (any object with `complete(prompt, *, model=None) -> str`); no HTTP or `agy` required. `NewsSectionEngine`, `EnvironmentalEngine` and `BriefingPublisher` can also be passed in pre-built.

## Gotchas

- **`agy` must be on PATH.** The systemd units set `Environment=PATH=%h/.local/bin:…` to ensure this. Without it `agy` raises `OSError`, returns `""`, and the briefing degrades silently. `AntigravityBackend` logs to stderr on failure — check the journal.
- **`AGY_BIN` for absolute path.** Set `AGY_BIN=/home/youruser/.local/bin/agy` in `.env` as an alternative to PATH if needed.
- **`agy` auth is `$HOME`-dependent.** The CLI authenticates from files under `$HOME`. Systemd user services inherit the correct `HOME`, so auth works without extra env vars.
- **Flush waits until 05:45.** `BriefingPublisher.wait_until_schedule` blocks until `HH:MM >= 05:45` unless `FORCE_FLUSH=true`. Always use `--dry-run` or set `FORCE_FLUSH=true` for manual testing.
- **Single sanitize per string.** `sanitize_summary_text` HTML-escapes then unescapes `<b>`. Calling it twice double-escapes `&`. Apply exactly once per output string.
- **`OLLAMA_MODEL_NAME` is gone.** Replaced by `AGY_MODEL` / `AGY_MARKET_MODEL`. Remove from `.env` if upgrading from an older checkout.
- **Sync units after editing `ops/systemd/`.** Changes there don't take effect until `sync_systemd_units.py` + `daemon-reload`.
- **`python` not `python3`.** The venv uses `.venv/bin/python`; bare `python` is not on PATH.
- **HTTP client must follow redirects.** The shared `httpx.Client` in `pipeline.py` sets `follow_redirects=True`. Without it, any feed URL that 301s (e.g. MarketWatch's `/rss/marketpulse` and `/rss/topstories`) silently returns 0 parsed items instead of an error — see [ERRORS.md](ERRORS.md).
- **Pollen data comes from pollen.com (IQVIA), not houstonpollen.com.** The original source (a scraped RSS blog) went stale for 7+ weeks and was dropped. `EnvironmentalEngine._fetch_pollen` in `services/environmental.py` calls the unofficial `https://www.pollen.com/api/forecast/{current/pollen,outlook}/<zip>` JSON endpoints — no API key, but they require a `Referer: https://www.pollen.com/`-style header and are undocumented, so the response shape could change without notice. It compares `ForecastDate` to `target_date` and prefixes `⚠️ No newer report since <date>` if it's more than `stale_after_days` (2) old, so a source outage degrades visibly instead of silently showing old data as current.
