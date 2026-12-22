# Errors & Pitfalls — DailySummary

---

## A section shows fewer stories than `NEWS_STORY_LIMIT` (often S&P 500 specifically)

**Symptom**: A news section renders with 1-2 stories instead of the configured `NEWS_STORY_LIMIT` (default 3), most often S&P 500 or Market Update, while other sections look full.
**Cause**: `NewsSectionEngine._fetch_spec_candidates` (`services/news_engine.py`) parsed each feed with `parse_rss_items(response.text, limit=spec.candidate_limit)` — capping the *raw* per-feed fetch at `candidate_limit` (default 12) before the 14-day sent-URL exclusion filter ever ran. Real feeds carry far more than 12 items (CNBC and MarketWatch's feeds run 30 deep, NYT Economy 20), but slow-churn feeds — financial news especially — keep the same handful of stories at the top for days. On a slow-news day the top 12 items of a feed can be entirely stories already sent in the last 14 days, so the exclusion filter had nothing fresh left to find, even though 8-18 genuinely unsent items sat further down the same feed, never fetched.
**Fix**: The raw per-feed fetch now uses its own constant, `_RAW_ITEM_FETCH_LIMIT = 40` in `news_engine.py`, independent of `spec.candidate_limit` (which still correctly caps the *selected* candidate pool after ranking and exclusion). To diagnose a recurrence, call `NewsSectionEngine._fetch_spec_candidates` directly with the real `BriefingJournal.get_sent_urls(lookback_days=14)` exclude set and compare the candidate count against `story_limit` — or just compare `daily-summary --dry-run` story counts against `NEWS_STORY_LIMIT` after a run.

---

## Weekly test report fails `test_app_config_from_env_success` with a real secret in the diff

**Symptom**: `daily-summary-test-report --dry-run tests/python` reports 1 failure in `test_config.py::test_app_config_from_env_success`, even though `.venv/bin/python -m pytest tests/python` passes cleanly. The assertion diff shows a real credential (e.g. the Telegram bot token) instead of the test's `"test_token"`.
**Cause**: `test_report.main()` called `AppConfig.from_env(args.env_file)` — which `load_dotenv`s the real `.env` — *before* `send_test_report` spawned the pytest subprocess. `load_dotenv(..., override=False)` mutates the process-wide `os.environ`, and `subprocess.run` inherits the parent's environment by default, so the child pytest process saw the real secrets already set. `test_app_config_from_env_success` relies on `override=False` semantics (its own tmp `.env` should win when nothing is already set) and failed against the leaked real values instead. Only reproducible with a real `.env` present — CI/dev environments without one never see it.
**Fix**: `main()` now snapshots `os.environ.copy()` before calling `AppConfig.from_env`, and passes that snapshot as `env=` through `send_test_report` → `run_pytest` → `subprocess.run`, so the pytest child never inherits secrets the parent loaded. Regression tests: `test_run_pytest_shields_subprocess_from_vars_outside_the_given_env` (direct subprocess isolation) and `test_main_snapshots_env_before_loading_dotenv_so_secrets_cannot_leak` (end-to-end) in `test_test_report.py`.

---

## S&P 500 (or Market Update) section missing from the briefing

**Symptom**: The `📊 S&P 500 Deep-Dive` section is absent from some days' briefings entirely (not just short). `history.json` benchmark entries show `"S&P 500": 0s` for that run with no summarizer call time logged.
**Cause**: The shared `httpx.Client` (`pipeline.py`) didn't set `follow_redirects=True`. MarketWatch's `/rss/marketpulse` and `/rss/topstories` feeds permanently return HTTP 301, so the feed fetch got a redirect stub instead of RSS XML and `parse_rss_items` returned `[]`. On days when the remaining CNBC/NYT feeds got mostly filtered out by the previously-sent-URL exclusion, the whole section's candidate pool hit zero and the composer silently skips adding the section (no fallback message).
**Fix**: Ensure `httpx.Client(..., follow_redirects=True)` in `pipeline.py`. Verify with `curl -sI <feed-url>` for any new feed URL added to `constants.py` — a 301/302 there means it needs redirects followed, not that the feed is dead.

---

## Allergy line shows a stale date or is empty

**Symptom**: The `🤧 Allergy:` line under Weather & Allergy is prefixed with `⚠️ No newer report since <date>`, is empty, or `daily-summary --dry-run` raises on the pollen call.
**Cause (history)**: The section originally scraped `houstonpollen.com`'s RSS feed. That source went stale for 7+ weeks (last report May 15, 2026 while briefings ran into July) and was replaced with the unofficial IQVIA/pollen.com JSON API (now in `services/environmental.py`), which has no key but requires a same-site `Referer` header and can change its response shape without notice.
**Fix**: `EnvironmentalEngine._fetch_pollen` hits `https://www.pollen.com/api/forecast/{current/pollen,outlook}/<zip>`. If it starts erroring, `curl -A 'Mozilla/5.0' -H 'Referer: https://www.pollen.com/' https://www.pollen.com/api/forecast/current/pollen/<zip>` to check whether the endpoint moved or the response shape changed (`Location.periods[].Type == "Today"` / `.Index` / `.Triggers`). The `⚠️ No newer report since` prefix (`stale_after_days` on `EnvironmentalEngine`) means `ForecastDate` is more than 2 days old — that's the source silently going stale again, not a parsing bug.

---

## agy not found under systemd timer (summaries degrade)

**Symptom**: Briefing sends successfully but all news summaries are raw `record.description` fallbacks; S&P 500 shows the canned "Mixed signals across the latest S&P 500 headlines" outlook. The briefing opens with a `⚠️ AI summaries failed` message, and the journal shows `[BriefingSummarizer] Summary call failed: 'agy' could not run: [Errno 2] No such file or directory`.  
**Cause**: The systemd user service runs with a stripped PATH that doesn't include `~/.local/bin` where `agy` is installed. `BriefingSummarizer` catches the failure and falls back so the pipeline continues.  
**Fix**: Confirm `ops/systemd/daily-summary.service` contains `Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin`, then run `python scripts/sync_systemd_units.py && systemctl --user daemon-reload`. Alternatively set `AGY_BIN=~/.local/bin/agy` in `.env` to bypass PATH lookup entirely.

---

## Briefing never sends (stuck waiting for 05:45)

**Symptom**: `daily-summary` process hangs indefinitely during a manual run.  
**Cause**: `BriefingPublisher.wait_until_schedule` polls until `HH:MM >= 05:45` before sending unless `FORCE_FLUSH=true`.  
**Fix**: Add `FORCE_FLUSH=true` to `.env` for manual runs, or use `--dry-run` which skips the wait entirely.

---

## Double-escaped HTML entities in Telegram messages (`&amp;amp;`, `&lt;b&gt;`)

**Symptom**: Telegram messages render literal `&amp;` or show `<b>` as text instead of bold.  
**Cause**: `sanitize_summary_text` was called more than once on the same string, or `escape_html_text` was applied to a string that already contained `<b>` tags.  
**Fix**: Apply `sanitize_summary_text` exactly once per output string, as late as possible in the rendering pipeline. Never call it on already-escaped content.

---

## `OLLAMA_MODEL_NAME` causes startup failure after upgrade

**Symptom**: `ValueError: Missing required env vars: OLLAMA_MODEL_NAME` on startup.  
**Cause**: Old `.env` file still has `OLLAMA_MODEL_NAME` set, but the field was removed from `AppConfig.REQUIRED_ENV_VARS` when Ollama was replaced by `agy`. Actually the inverse: the old var is *extra*, but if someone copies a new `.env.example` and omits the now-required vars the error triggers for those.  
**Fix**: Remove `OLLAMA_MODEL_NAME` from `.env`. Add `AGY_MODEL`, `AGY_MARKET_MODEL`, and `AGY_BIN` if you want non-default values (all are optional with sensible defaults).

---

## `python` command not found

**Symptom**: `python: command not found` when running project scripts.  
**Cause**: The system only has `python3`; bare `python` is not on PATH.  
**Fix**: Use `.venv/bin/python` (after setting up the venv) or `python3`. The sync script must be called as `.venv/bin/python scripts/sync_systemd_units.py`.

---

## Systemd unit changes don't take effect

**Symptom**: Edits to `ops/systemd/*.service` or `*.timer` have no effect at runtime.  
**Cause**: The installed units in `~/.config/systemd/user/` are stale copies.  
**Fix**: Run `.venv/bin/python scripts/sync_systemd_units.py && systemctl --user daemon-reload` after every edit to `ops/systemd/`.
