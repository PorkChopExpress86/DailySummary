# Memory — DailySummary Decision Log

Newest first. Only records decisions, dead ends, and constraints not obvious from code or git log.

---

## 2026-12-21 — Moved to Gemini Helium (Medium), with a weekly model check

Both `agy` calls now use `Gemini Helium (Medium)`, the successor to Hydrogen in the same speed/cost tier. `model_check.py` looks for the next successor every Sunday, because an `agy` rename had silently broken summaries for three days.

`agy models` gives no release dates or tiers, so `agy` researches them on the web, but it never edits the code. Python applies the answer only if it is a listed Gemini model at Medium effort with a later release date, and it passes a live trial and the test suite. Other vendors are excluded on purpose. The edit is left uncommitted so a person reviews it.

## 2026-08-18 — Fixed S&P 500 (and other slow-churn feeds) starving to 1-2 stories

User reported the S&P 500 section showing only 1 story. `history.json` showed it had been full (3 stories) through 2026-08-16, then dropped to 1 starting the 2026-08-17 10:45 UTC systemd run — before the `947c233`/`24e823d` refactor commits even landed (those were pushed later that day), so this predates and is unrelated to that work.

Traced live: `NewsSectionEngine._fetch_spec_candidates` called `parse_rss_items(response.text, limit=spec.candidate_limit)` — capping each feed's *raw* fetch at 12 items before the 14-day sent-URL exclusion filter ran. Live check showed CNBC and MarketWatch's S&P feeds each carry 30 items, NYT Economy 20 — but 34 of the 36 raw items fetched (top-12-per-feed) were already in the 218-URL, 14-day sent history, leaving only 2 candidates before cross-section dedupe even got a chance to run. Financial feeds churn slowly enough that the same handful of stories sit at the top for days, so on any low-news day the top-12 cutoff and the anti-repeat window compound: the filter only ever sees already-excluded items.

Fix: raw per-feed fetch now uses its own `_RAW_ITEM_FETCH_LIMIT = 40` constant in `news_engine.py`, independent of `spec.candidate_limit` (still correctly caps the selected pool after ranking/exclusion). Verified live: S&P candidates went from 2 to 12 with the fix, and a real `--dry-run` produced 3 stories again. Regression test in `test_news_engine.py` proves it — confirmed it fails without the fix (asserted `set() == {2 URLs}`) and passes with it.

## 2026-08-17 — Fixed a real secret leak in the weekly test report

Running `daily-summary-test-report --dry-run tests/python` for real (with the repo's actual `.env` present) always failed one test — `test_config.py::test_app_config_from_env_success` — with a real Telegram bot token in the assertion diff instead of the test's own `"test_token"`. Plain `pytest tests/python` passed cleanly, so this was invisible to the normal dev loop.

Cause: `test_report.main()` built `AppConfig.from_env(args.env_file)` — which `load_dotenv`s the real `.env` into the process's `os.environ` — before `send_test_report` spawned the pytest subprocess. `load_dotenv(override=False)` mutates global state, and `subprocess.run` inherits the parent's environment by default, so the child pytest process saw the real secrets already set, and the test asserting its own tmp `.env` values win lost that race. This predates today's refactors (same ordering existed at `81ca4b5`) — it surfaced only because this was the first time the weekly-report tool was run for real against this session's environment.

Fix: `main()` snapshots `os.environ.copy()` before calling `AppConfig.from_env`, and threads that snapshot as `env=` through `send_test_report` → `run_pytest` → `subprocess.run`. Two regression tests added (see `ERRORS.md`). Also worth noting: the leaked token was visible in captured subprocess stdout, which on a real (non-dry-run) failing run gets truncated into the prompt sent to `agy` — so this bug was a secret-exposure path to an external LLM call, not just a flaky test.

## 2026-08-17 — Global deduplication narrowed to records

`apply_global_section_dedupe` still took `summaries_by_section` alongside the records and returned both, a leftover from when summarization ran *before* deduplication. Since the engine refactor it runs first, so the only caller passed `dummy_summaries = [[] for _ in range(spec_count)]` and discarded the second return value. Signature is now `(records_by_section, priority=None) -> list[list[RSSRecord]]`.

`filter_summaries_for_kept_indexes` went with it, and with it two pieces of dead cleverness: the `"market outlook:"` line special case (the outlook is produced by `BriefingSummarizer.assess_market_outlook` now, not smuggled through a summaries list) and `sp500_index = section_count - 1 if section_count >= 4`, a positional convention that duplicated `SectionSpec.requires_market_outlook`. The dedupe tests dropped their summaries assertions — that behaviour no longer exists — and gained a check that the Market section keeps the syndicated headline the S&P section loses.

## 2026-08-17 — Briefing composition moved behind one ordered table

Section order, titles and benchmark step names were spread across four places joined by string equality: `SECTION_TITLES` and `SECTION_STEP_NAMES` in `constants.py`, `_default_news_specs` (which retyped every step name and hardcoded `"📊 S&P 500 Deep-Dive"`), and `build_report` (which hardcoded `"🧭 S&P 500 Market Outlook"` and ran the school menu inline while weather and news went through engines). A renamed step degraded to `0s` in the benchmark rather than failing.

Now `briefing.py` holds `default_briefing_table(config)` — eight `BriefingEntry` rows in delivery order — and `BriefingComposer.compose(target_date) -> Briefing`. `ordered_step_names` is derived from the table, so the benchmark ordering cannot drift from what ran. News rows carry their `SectionSpec` and read title/step name from it, so no string is written twice. Deleted: `ReportBuffer`, `DailySummaryPipeline.build_report`, `_default_news_specs`, `SECTION_TITLES`, `SECTION_STEP_NAMES`. `DailySummaryPipeline` stays the composition root (it's the seam every test injects through); `run()` is now compose → `BenchmarkRecord` → publish.

Constraints this was designed under, in case a later change wants to revisit them: output is byte-identical (message sequence, titles, and benchmark step-name keys — verified against the 31 benchmark entries already in `history.json`, since those are what diagnosed both the MarketWatch redirect and the URL-repetition bugs); phases stay sequential (overlapping the ~1s school-menu fetch would save nothing and muddy the timing series); and the table stays a plain ordered tuple rather than a section-plugin system, because no section change is actually planned. `test_pipeline.py` was deliberately left untouched so it enforces the compatibility promise; `test_briefing.py` covers the table-driven behaviour.

Known wart, deliberately not fixed here: `EnvironmentalEngine` measures with `int(time_fn())` deltas, so a sub-second fetch logs `Weather & Allergy: 0s`. Fixing it means changing recorded values mid-series, so it belongs in its own pass.

## 2026-08-17 — Retired the pre-engine twins and collapsed the summarizer seam

The `e963712` refactor added deep engines *beside* the modules they replaced, so four modules survived only because their tests pinned them: `services/weather.py` and `services/pollen.py` (imported by `pipeline.py`, never called — `EnvironmentalEngine` does the work), `services/history.py` (no production caller — `BriefingJournal` does), and `services/antigravity.py` (still constructed by the pipeline, but its prompt builders had zero callers and duplicated `BriefingSummarizer._build_*_prompt` verbatim). All four deleted, along with `pipeline.fetch_rss_records` / `fetch_section_records` / `format_weather_section` / `flush_buffer`, `models.SectionResult`, and `test_report.build_test_report_prompt`.

Two protocols also named the same seam — `SummarizeFn` (a callable, defined in both `services/antigravity.py` and `services/news_engine.py`) and `SummarizerBackend` (`.complete`) — so three call sites sniffed types to tell them apart. `SummarizerBackend` is now the only one; `CallableBackendAdapter` and the `isinstance`/`hasattr` branches are gone. `DailySummaryPipeline` takes a single `summarizer: BriefingSummarizer` instead of two callables, and `NewsSectionEngine` takes the same object rather than two loose functions.

That seam had already produced a live defect: `send_test_report`'s `elif summarizer is not None` and `else` branches were byte-identical, so an injected summarizer was discarded and the real `agy` CLI ran instead — which meant the *test suite itself* shelled out to `agy` twice per run. Fixed, and both tests now inject a fake backend.

Test coverage was ported, not dropped: the NWS fixture render and the null-`probabilityOfPrecipitation` case moved to `test_environmental.py`, the recorded-model-response sanitize case to `test_summarizer.py`, and the 14-day lookback-window exclusion to `test_publisher.py` as a `BriefingJournal` test.

## 2026-08-17 — Confirmed agy summarization runs on Gemini 3.7 Flash (Medium)

`DEFAULT_AGY_MODEL` / `DEFAULT_AGY_MARKET_MODEL` in `config.py` were bumped from `Gemini 3.5 Flash (Medium)` to `Gemini 3.7 Flash (Medium)` as part of commit e963712 without a log entry, and `.env.example` matched — but `CLAUDE.md` and `docs/OPTIMIZATION.md` still described the older 3.5/3.1 split. Docs corrected. There is no `.env` on this host, so the dataclass defaults are what actually run; `agy models` lists `Gemini 3.7 Flash (Medium)` (`gemini-3.7-flash-medium`), so the name is valid verbatim.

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
