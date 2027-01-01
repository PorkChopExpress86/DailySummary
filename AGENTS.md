# DailySummary

Python package that builds a daily briefing (school menu, weather and allergy, RSS news, S&P 500 outlook) and sends it to Telegram. Summaries come from the Antigravity CLI (`agy`); systemd user timers run it.

## Commands

Run from the repo root: `.env` and `history.json` resolve against the current directory. Use `.venv/bin/python`; bare `python` is not on PATH.

```bash
# Setup
python3 -m venv .venv && .venv/bin/python -m pip install -e .[dev]

# Tests (integrations are mocked; no network or agy needed)
.venv/bin/python -m pytest tests/python

# Preview the briefing: live feeds and agy, but no Telegram and no history write
.venv/bin/daily-summary --dry-run
.venv/bin/daily-summary --dry-run --date 2026-06-14

# Check .env only
.venv/bin/daily-summary --validate-config

# Preview the weekly test report
.venv/bin/daily-summary-test-report --dry-run tests/python

# Preview the weekly model check (no edit, no Telegram)
.venv/bin/daily-summary-model-check --dry-run

# Install units after editing ops/systemd/ (also reloads systemd and restarts the timers)
.venv/bin/python scripts/sync_systemd_units.py

# Logs from the scheduled run
journalctl --user -u daily-summary.service -n 50
```

Without `--dry-run`, `daily-summary` sends real Telegram messages. It holds them until 05:45; `FORCE_FLUSH=true` skips that wait and sends immediately.

## Configuration

`.env.example` documents the variables; `config.py` holds the required list and defaults. Keep `.env` values out of output, logs and commits.

## Architecture

```
src/dailysummary/
  cli.py              — argparse entrypoint → DailySummaryPipeline.run()
  pipeline.py         — composition root: wires engines → composer → publisher
  briefing.py         — default_briefing_table (what ships, in what order) + BriefingComposer
  publisher.py        — BriefingPublisher (05:45 gate, pacing) + BriefingJournal (atomic history.json)
  summarizer.py       — BriefingSummarizer (prompts), OutputValidator, AntigravityBackend (agy subprocess)
  test_report.py      — runs pytest, summarizes via agy, sends to Telegram
  model_check.py      — weekly: moves DEFAULT_AGY_MODEL to a newer comparable model
  config.py, constants.py (RSS feed URLs), models.py (domain dataclasses)
  formatting/html.py  — escape_html_text, sanitize_summary_text
  services/
    news_engine.py    — NewsSectionEngine: fetch → rank → dedupe → summarize → render
    rss.py            — RSS parsing, scoring, per-section selection
    dedupe.py         — cross-section story dedupe
    environmental.py  — Weather.gov (wttr.in fallback) + pollen.com
    schoolcafe.py     — lunch menu API
    telegram.py       — Bot API sender (HTML parse mode)
```

**Data flow:** `BriefingComposer.compose` runs the school menu, then weather and allergy, then one batched news call. The news engine excludes URLs sent in the last 14 days, dedupes across sections, and only then summarizes. `BriefingPublisher.publish` waits for 05:45, sends, and commits history.

**Sections:** `default_briefing_table` in `briefing.py` is the only place that sets section order, titles and benchmark step names. Add, reorder or rename sections there; feed URLs go in `constants.py`.

**Summarization:** every `agy` call goes through `BriefingSummarizer`. `backend` writes the per-story summaries (one line per story, in order) and the test report; `market_backend` writes the S&P 500 outlook.

## Conventions

- Typed, explicit Python: dataclasses for domain data, small service functions, `httpx` for HTTP.
- Inject fakes in tests. `DailySummaryPipeline` accepts `summarizer=`, a `BriefingSummarizer` built over any object with `complete(prompt, *, model=None) -> str`, as well as pre-built engines and publisher.
- Escape external text with `escape_html_text`. Pass model output through `sanitize_summary_text` exactly once; a second pass double-escapes `&`.

## Gotchas

- **`agy` failures don't stop the briefing.** `AntigravityBackend` raises `SummarizerError`; `BriefingSummarizer` logs it, records it in `failures` and falls back to raw RSS descriptions and a canned "Mixed signals…" outlook. The pipeline then sends a `⚠️ AI summaries failed` message first. Full errors are in the journal.
- **`agy` model names change.** `AGY_MODEL` and `AGY_MARKET_MODEL` (defaults in `config.py`) must match a name in `agy models` verbatim.
- **`config.py` may change by itself.** The Sunday 18:00 model check has `agy` look for a newer Gemini model in the same speed/cost tier, always at Medium effort. If it passes a trial and the tests, the check rewrites the `DEFAULT_AGY_MODEL` line, sends a Telegram message and leaves the edit uncommitted. Keep that line a plain string, and name the model only there so one edit covers everything.
- **`agy` needs PATH and `$HOME`.** The systemd units add `~/.local/bin` to PATH; an absolute `AGY_BIN` in `.env` also works. Its login lives under `$HOME`.
- **Redirecting feeds look empty.** The shared `httpx.Client` in `pipeline.py` needs `follow_redirects=True`, or feeds that 301 (such as MarketWatch) return 0 items with no error.
- **pollen.com is an undocumented API.** It needs a `Referer: https://www.pollen.com/` header and its response shape can change. Data more than 2 days old is labelled `⚠️ No newer report since <date>`.

## Read when relevant

- [ERRORS.md](ERRORS.md) — when something breaks: symptoms, causes and fixes for known failures.
- [MEMORY.md](MEMORY.md) — before changing a design: past decisions and rejected approaches.
- [GLOSSARY.md](GLOSSARY.md) — when naming or modelling something: the domain glossary.
- [skills/daily-summary-manager/SKILL.md](skills/daily-summary-manager/SKILL.md) — when adding a feed, debugging an API or tuning prompts.
- [docs/SCHOOL_CAFE_API.md](docs/SCHOOL_CAFE_API.md) — when changing the lunch menu fetch.
- [docs/systemd-timer.md](docs/systemd-timer.md) and [docs/systemd-user-unit-paths.md](docs/systemd-user-unit-paths.md) — when changing the schedule or units.
