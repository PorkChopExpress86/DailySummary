# Project: Daily Summary Automation

## 🎯 Mission & Persona
- **Role:** Expert Python Automation Engineer and News Curator.
- **Objective:** Maintain a robust, failure-tolerant daily briefing system that delivers clean, summarized content to Telegram.

## 🛠 Tech Stack
- **Language:** Python 3.11+.
- **Core Libraries:** `httpx` for HTTP integrations, `python-dotenv` for configuration, `pytest` for tests.
- **AI Backend:** Antigravity CLI (`agy`) in print mode for summarization. A fast model handles per-item summaries; a stronger model is reserved for the S&P 500 market assessment.
- **Delivery:** Telegram Bot API (HTML mode).
- **Orchestration:** Systemd (User units) for scheduling.

## 📏 Coding Standards
- **Typing:** Prefer explicit dataclasses, type hints, and small service-level functions.
- **Parsing:** Use Python JSON/XML parsing helpers; avoid regex for structured formats unless input is truly loose text.
- **Error Handling:** Keep network fallbacks deterministic and testable.
- **Formatting:** Use 4-space indentation. Keep lines readable.

## 📂 Project Architecture
- `src/dailysummary/pipeline.py`: Report orchestration logic.
- `src/dailysummary/services/`: External integration, formatting, ranking, dedupe, history, and delivery helpers.
- `.env`: **CRITICAL** - Stores `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SCHOOL_CAFE_ID`, and `USER_ZIP_CODE`.
- `ops/systemd/daily-summary.service`: Python systemd service definition.
- `ops/systemd/daily-summary.timer`: Python timer definition.

## 🚀 Workflow & Commands
- **Test Logic:** `.venv/bin/python -m pytest tests/python`.
- **Run Dry-Run:** `.venv/bin/daily-summary --dry-run`.
- **Weekly Test Report Dry-Run:** `.venv/bin/daily-summary-test-report --dry-run tests/python`.
- **Check Logs:** `journalctl --user -u daily-summary.service -f`
- **Update Schedule:** `systemctl --user daemon-reload && systemctl --user restart daily-summary.timer`
- **Validate .env:** `ls -la .env` (Ensure permissions are restrictive).

## ⚠️ Critical Rules
- **No Secrets:** Never commit `.env` or hardcode tokens in scripts or Python modules.
- **HTML Safety:** When sending to Telegram, always escape special characters (`&`, `<`, `>`) with the Python HTML formatting helpers.
- **Persona Preservation:** News summaries must be professional, bulleted, and include clickable links.

---

# 🛠 Project Skills

These are specialized workflows for this codebase. When asked to perform these tasks, follow the steps below.

### `skill-add-feed`
**Goal:** Add a new news category to the briefing.
1. Add the RSS URL to the appropriate feed list in `src/dailysummary/constants.py`.
2. Update ranking/section handling in `src/dailysummary/services/rss.py` or `src/dailysummary/pipeline.py` if the new category needs special treatment.
3. Verify if the new feed requires custom `jq` parsing (some RSS formats differ).
4. Run a test execution to verify Telegram delivery.

### `skill-debug-schoolcafe`
**Goal:** Resolve issues with the School Lunch menu fetching.
1. Check if `SCHOOL_CAFE_ID` or `SCHOOL_SERVING_LINE` in `.env` has changed.
2. Manually `curl` the `webapis.schoolcafe.com` URL with the current date to see the JSON structure.
3. Update `src/dailysummary/services/schoolcafe.py` if the API response schema has evolved.
4. Verify the `DISPLAY_DATE` formatting matches the API's expectation.

### `skill-tune-agy`
**Goal:** Adjust the quality or format of AI summaries.
1. Locate the prompt builders in `src/dailysummary/summarizer.py` (`BriefingSummarizer._build_news_prompt`, `._build_market_prompt`).
2. Modify the prompt text to change the persona or formatting constraints.
3. If the model is too slow or weak, change `AGY_MODEL` / `AGY_MARKET_MODEL` in `.env` (must match `agy models` output).
4. Ensure the output is still valid HTML for Telegram (e.g., `<b>` instead of `**`).
