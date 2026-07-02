# Errors & Pitfalls — DailySummary

---

## S&P 500 (or Market Update) section missing from the briefing

**Symptom**: The `📊 S&P 500 Deep-Dive` section is absent from some days' briefings entirely (not just short). `history.json` benchmark entries show `"S&P 500": 0s` for that run with no summarizer call time logged.
**Cause**: The shared `httpx.Client` (`pipeline.py`) didn't set `follow_redirects=True`. MarketWatch's `/rss/marketpulse` and `/rss/topstories` feeds permanently return HTTP 301, so `fetch_rss_records` got a redirect stub instead of RSS XML and `parse_rss_items` returned `[]`. On days when the remaining CNBC/NYT feeds got mostly filtered out by the previously-sent-URL exclusion, the whole section's candidate pool hit zero and `build_report` silently skips adding the section (no fallback message).
**Fix**: Ensure `httpx.Client(..., follow_redirects=True)` in `pipeline.py`. Verify with `curl -sI <feed-url>` for any new feed URL added to `constants.py` — a 301/302 there means it needs redirects followed, not that the feed is dead.

---

## Allergy line shows generic site text instead of pollen/mold counts

**Symptom**: The `🤧 Allergy:` line under Weather & Allergy shows boilerplate like "Detailed pollen and mold reports for Houston Texas..." or an unrelated announcement instead of actual pollen counts.
**Cause**: `parse_pollen_feed` (`services/pollen.py`) used to grab `<title>`/`<description>` by fixed global index `[1]`. The live feed's `<image><title>` block duplicates the channel `<title>` right before the first `<item>`, shifting the index so `[1]` resolved to that duplicate rather than the first item. Even after accounting for that, the feed sometimes publishes a non-report announcement item ahead of the actual report.
**Fix**: `parse_pollen_feed` now parses within `<item>...</item>` blocks only and picks the first item whose title matches `Pollen:\s*\w+` (falls back to the first item if none match). If this breaks again, check whether HoustonPollen.com changed its title format away from `"<date>: ... Pollen: <level>. Mold: <level>"`.

---

## agy not found under systemd timer (silent summary degradation)

**Symptom**: Briefing sends successfully but all news summaries are raw `record.description` fallbacks; S&P 500 shows the canned "Mixed signals across the latest S&P 500 headlines" outlook. Journal shows `[antigravity] 'agy' invocation failed: [Errno 2] No such file or directory`.  
**Cause**: The systemd user service runs with a stripped PATH that doesn't include `~/.local/bin` where `agy` is installed. The `AntigravitySummarizer` catches `OSError` and returns `""` so the pipeline continues without failing.  
**Fix**: Confirm `ops/systemd/daily-summary.service` contains `Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin`, then run `python scripts/sync_systemd_units.py && systemctl --user daemon-reload`. Alternatively set `AGY_BIN=/home/specter/.local/bin/agy` in `.env` to bypass PATH lookup entirely.

---

## Briefing never sends (stuck waiting for 05:45)

**Symptom**: `daily-summary` process hangs indefinitely during a manual run.  
**Cause**: `flush_buffer` polls until `HH:MM >= 05:45` before sending unless `FORCE_FLUSH=true`.  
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
