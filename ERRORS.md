# Errors & Pitfalls — DailySummary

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
