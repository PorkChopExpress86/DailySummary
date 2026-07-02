# Memory — DailySummary Decision Log

Newest first. Only records decisions, dead ends, and constraints not obvious from code or git log.

---

## 2026-07-01 — Fixed S&P 500 sometimes missing and allergy section showing no real data

Two unrelated bugs, found by reviewing live feed output against `history.json`. (1) The shared `httpx.Client` in `pipeline.py` never set `follow_redirects=True`, and MarketWatch's two RSS feeds (`/rss/marketpulse`, `/rss/topstories` — used by S&P 500 and Market Update respectively) permanently 301-redirect to `feeds.content.dowjones.io`. Every fetch of those feeds silently returned 0 items; `history.json` showed two prior runs logging `"S&P 500": 0s"` and dropping the section entirely (no fallback exists when `section_records[sp500_index]` is empty). (2) `parse_pollen_feed` in `services/pollen.py` grabbed `<title>`/`<description>` by fixed index `[1]` across the whole XML doc, but the live feed has an `<image><title>` tag duplicating the channel title before the first real `<item>`, so index `[1]` was actually generic channel boilerplate, never real pollen/mold data. Rewrote it to parse per-`<item>` and prefer the first one matching a `Pollen: <level>` title pattern (the feed occasionally publishes non-report announcement posts ahead of an actual report). Note: as of this fix, HoustonPollen.com's feed hasn't published a new report since 2026-05-15 — the allergy line will show stale-but-real data until the site updates again.

## 2026-06-14 — Weather report trimmed to headline-only, 3 periods

Each weather period was emitting a full `detailedForecast` paragraph (~3 sentences) that restated information already in the headline (condition, temp, precip %, wind). Removed the detail entirely from `format_weather_period` in `services/weather.py` and also removed the now-dead `_clean_detail_sentence` helper. Default period count dropped from 4 to 3 (Today / Tonight / Tomorrow) — the fourth period (Tomorrow Night) added little morning-briefing value.

## 2026-06-14 — Cross-day URL deduplication to prevent stale articles repeating

Analysis of `history.json` showed S&P 500 and Market sections were repeating 20–42% of the same URLs on consecutive days because CNBC/NYT articles linger at the top of RSS feeds. Added `load_sent_urls()` to `services/history.py` (extracts normalized URLs from history entries within a 14-day window) and `exclude_urls` param to `select_impactful_records()` in `services/rss.py`. The pipeline loads sent URLs once per run at the start of `build_report` and passes the frozenset through `fetch_section_records` so previously-seen articles are skipped before candidate scoring.

## 2026-06-14 — Switched all agy calls to Gemini 3.5 Flash (Medium)

Both `DEFAULT_AGY_MODEL` and `DEFAULT_AGY_MARKET_MODEL` in `config.py` changed from their original values (`Flash (Low)` and `Pro (Low)`) to `Gemini 3.5 Flash (Medium)`. The two-model split was removed in favour of a single consistent model for all summarization including the S&P 500 market assessment.

## 2026-06-14 — Replaced Ollama with Antigravity (agy) CLI

Summarization was previously done via local Ollama HTTP API (`services/ollama.py`). Replaced entirely with `AntigravitySummarizer` in `services/antigravity.py`, which shells out to `agy -p <prompt> --model <model>`. The High-tier models (`Gemini 3.5 Flash (High)`, `Gemini 3.1 Pro (High)`) were tested and rejected — both exceeded 200s per call. Settled on `Gemini 3.5 Flash (Low)` (~4s, N-lines-in-order contract confirmed) for per-item summaries and `Gemini 3.1 Pro (Low)` (~11s) for a dedicated S&P 500 market assessment run. Auth proved `$HOME`-dependent only, so no credentials need to be threaded through the environment. The systemd units required an explicit `Environment=PATH=%h/.local/bin:…` because agy is not on the default stripped PATH.

## 2026-06-13 — Added Hacker News section

Added `NEWS_FEEDS_HACKER_NEWS` and a fourth section (`💻 Hacker News`) alongside existing US/Global/Market/S&P 500 sections. Section count is now dynamic (`len(feeds) + 1`) so adding future sections doesn't require touching thread pool sizes or index literals.

## 2026-06-13 — S&P 500 gets dedicated market_summarizer call

The S&P 500 section makes two concurrent agy calls: one for per-story summaries (same fast model as all sections) and one dedicated `assess_market_outlook` call using the stronger Pro model. The outlook call returns a single prose block with directional bias, dominant driver, flip risk, and a concrete watchpoint. Falls back to `extract_market_outlook` (scans summaries for a "Market Outlook:" line) if the dedicated call returns empty.

## 2026-06-xx — Python rewrite replaces Bash runtime

All logic migrated from a Bash script to a typed Python package under `src/dailysummary/`. Key design choices: `DailySummaryPipeline` is a frozen dataclass with injectable `summarizer`, `market_summarizer`, `sleep_fn`, `now_fn`, and `time_fn` for deterministic testing without live HTTP. `ReportBuffer` enforces section ordering. HTML is rendered once and sanitized exactly once per string (`sanitize_summary_text` must not be called twice — double-escapes `&`).

## 2026-06-xx — Story ranking and candidate pool

`select_impactful_records` in `services/rss.py` pulls a larger candidate pool (`NEWS_CANDIDATE_LIMIT`, default 12) then ranks and trims to `NEWS_STORY_LIMIT` (default 3). This was added after early runs showed the raw top-N from any single feed produced repetitive or low-impact results. Global cross-section deduplication (`apply_global_section_dedupe`) runs after all feeds are fetched to prevent the same story appearing in multiple sections.

## 2026-06-xx — Flush waits until 05:45 by design

The timer fires at 05:30 to allow RSS feeds time to update. `flush_buffer` then blocks until 05:45 before sending. `FORCE_FLUSH=true` bypasses this for manual runs and `--dry-run` skips the wait entirely.
