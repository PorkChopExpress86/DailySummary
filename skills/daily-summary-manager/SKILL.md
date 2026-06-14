---
name: daily-summary-manager
description: Expert maintenance and extension of the Daily Summary automation system. Use when adding RSS feeds, debugging API responses (SchoolCafe, Weather, Allergy), or tuning AI summarization prompts.
---

# Daily Summary Manager

This skill provides procedural knowledge for maintaining the Python automation package under `src/dailysummary/` and its associated systemd timers.

## 🛠 Workflows

### 1. Adding a New News Category
When adding a new RSS feed:
- **Location:** Update the feed lists in `src/dailysummary/constants.py`.
- **Logic Check:** Most RSS feeds use standard `<item>` tags.
- **Verification:** Run `.venv/bin/python -m pytest tests/python` to ensure parsing logic holds, then run `.venv/bin/daily-summary --dry-run` for a live preview.

### 2. Debugging API Failures
- **SchoolCafe:** The API is sensitive to `SchoolId` and `ServingDate`. If the menu is missing, manually test with:
  `curl -s "https://webapis.schoolcafe.com/api/CalendarView/GetWeeklyMenuitems?SchoolId=$SCHOOL_CAFE_ID&ServingDate=$(date +%Y-%m-%d)"`
- **Weather:** If Weather.gov or ZIP geocoding output changes, update `src/dailysummary/services/weather.py` and fixtures.
- **Allergy (HoustonPollen):** If the feed structure changes, update `src/dailysummary/services/pollen.py` and fixtures.

### 3. Tuning AI Summarization
- **Prompting:** `src/dailysummary/services/antigravity.py` contains the `agy` prompt helpers (`summarize_records_prompt`, `market_outlook_prompt`) and the `AntigravitySummarizer` CLI wrapper.
- **Formatting:** Ensure the prompt explicitly asks for `<a>` tags and `<b>` tags for Telegram HTML compatibility.
- **Model:** If summarization is slow or hallucinating, change `AGY_MODEL` (per-item) or `AGY_MARKET_MODEL` (S&P 500 outlook) in `.env`. Names must match `agy models` output verbatim.

### 4. Scheduling & Systemd
- **Service:** `daily-summary.service` (User unit).
- **Timer:** `daily-summary.timer`.
- **Commands:**
  - `systemctl --user status daily-summary.timer`
  - `journalctl --user -u daily-summary.service -n 50`

## ⚠️ Safety Guardrails
- **.env Protection:** Never print the full contents of `.env` to logs.
- **Sanitization:** Always sanitize strings before passing them to `curl --data-urlencode` for Telegram.
- **Dependency Check:** Ensure `.venv` is installed with `pip install -e .[dev]` and the `agy` CLI is installed and authenticated for the running user before live execution.
