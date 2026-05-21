---
name: daily-summary-manager
description: Expert maintenance and extension of the Daily Summary automation system. Use when adding RSS feeds, debugging API responses (SchoolCafe, Weather, Allergy), or tuning AI summarization prompts.
---

# Daily Summary Manager

This skill provides procedural knowledge for maintaining the Bash automation script at `scripts/bash/daily_summary.sh` and its associated systemd timers.

## 🛠 Workflows

### 1. Adding a New News Category
When adding a new RSS feed:
- **Location:** Update the feed variables in `scripts/bash/daily_summary.sh`.
- **Logic Check:** Most RSS feeds use standard `<item>` tags.
- **Verification:** Run `./tests/test_daily_summary.sh` to ensure parsing logic holds, then run `./scripts/bash/daily_summary.sh` for a live test.

### 2. Debugging API Failures
- **SchoolCafe:** The API is sensitive to `SchoolId` and `ServingDate`. If the menu is missing, manually test with:
  `curl -s "https://webapis.schoolcafe.com/api/CalendarView/GetWeeklyMenuitems?SchoolId=$SCHOOL_CAFE_ID&ServingDate=$(date +%Y-%m-%d)"`
- **Weather (wttr.in):** If the output format changes, adjust the `WEATHER_RAW` curl command parameters.
- **Allergy (HoustonPollen):** This uses a fragile `grep -oP` regex. If the website structure changes, inspect the raw HTML and update the regex patterns.

### 3. Tuning AI Summarization
- **Prompting:** The `summarize_with_links` function contains the system prompt for Ollama. 
- **Formatting:** Ensure the prompt explicitly asks for `<a>` tags and `<b>` tags for Telegram HTML compatibility.
- **Model:** If summarization is slow or hallucinating, suggest changing `OLLAMA_MODEL_NAME` in `.env`.

### 4. Scheduling & Systemd
- **Service:** `daily-summary.service` (User unit).
- **Timer:** `daily-summary.timer`.
- **Commands:**
  - `systemctl --user status daily-summary.timer`
  - `journalctl --user -u daily-summary.service -n 50`

## ⚠️ Safety Guardrails
- **.env Protection:** Never print the full contents of `.env` to logs.
- **Sanitization:** Always sanitize strings before passing them to `curl --data-urlencode` for Telegram.
- **Dependency Check:** Ensure `jq`, `curl`, and `ollama` are present before execution.
