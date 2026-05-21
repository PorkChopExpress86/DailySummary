# Project: Daily Summary Automation

## 🎯 Mission & Persona
- **Role:** Expert Bash Automation Engineer and News Curator.
- **Objective:** Maintain a robust, failure-tolerant daily briefing system that delivers clean, summarized content to Telegram.

## 🛠 Tech Stack
- **Language:** Bash (with POSIX-compatible scripting where possible).
- **Core Tools:** `curl` (API/RSS fetching), `jq` (JSON/Data parsing), `sed`/`grep` (Text processing).
- **AI Backend:** Ollama (running `llama3` or similar) for summarization.
- **Delivery:** Telegram Bot API (HTML mode).
- **Orchestration:** Systemd (User units) for scheduling.

## 📏 Coding Standards
- **Variable Safety:** Always quote variables to prevent word splitting (`"$VAR"`).
- **Bashisms:** Prefer `[[ ... ]]` over `[ ... ]` for tests and `$( ... )` over backticks.
- **Functions:** Use `local` for all variables inside functions to avoid scope pollution.
- **Parsing:** Use `jq` for all JSON manipulation. Avoid regex for JSON unless absolutely necessary.
- **Error Handling:** Check command exit codes (`$?`) after critical `curl` calls.
- **Formatting:** Use 4-space indentation. Keep lines readable.

## 📂 Project Architecture
- `scripts/bash/daily_summary.sh`: Legacy Bash orchestration logic.
- `.env`: **CRITICAL** - Stores `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SCHOOL_CAFE_ID`, and `USER_ZIP_CODE`.
- `ops/systemd/bash/daily-summary.service`: Bash systemd service definition.
- `ops/systemd/bash/daily-summary.timer`: Bash timer definition.

## 🚀 Workflow & Commands
- **Test Logic:** `./tests/test_daily_summary.sh` (Mocks all external APIs).
- **Run Bash Manually:** `./scripts/bash/daily_summary.sh` (Ensure Ollama is running).
- **Run Python Dry-Run:** `./scripts/daily_summary_py.sh --dry-run`.
- **Check Logs:** `journalctl --user -u daily-summary.service -f`
- **Update Schedule:** `systemctl --user daemon-reload && systemctl --user restart daily-summary.timer`
- **Validate .env:** `ls -la .env` (Ensure permissions are restrictive).

## ⚠️ Critical Rules
- **No Secrets:** Never commit `.env` or hardcode tokens in scripts or Python modules.
- **HTML Safety:** When sending to Telegram, always escape special characters (`&`, `<`, `>`) or use `sed` to sanitize titles.
- **Persona Preservation:** News summaries must be professional, bulleted, and include clickable links.

---

# 🛠 Project Skills

These are specialized workflows for this codebase. When asked to perform these tasks, follow the steps below.

### `skill-add-feed`
**Goal:** Add a new news category to the briefing.
1. Add the RSS URL to the variable section in `scripts/bash/daily_summary.sh` or `src/dailysummary/constants.py` depending on runtime.
2. Update the `FEEDS` associative array in the "News Sections" part of the script.
3. Verify if the new feed requires custom `jq` parsing (some RSS formats differ).
4. Run a test execution to verify Telegram delivery.

### `skill-debug-schoolcafe`
**Goal:** Resolve issues with the School Lunch menu fetching.
1. Check if `SCHOOL_CAFE_ID` or `SCHOOL_SERVING_LINE` in `.env` has changed.
2. Manually `curl` the `webapis.schoolcafe.com` URL with the current date to see the JSON structure.
3. Update the `jq` filter in the script if the API response schema has evolved.
4. Verify the `DISPLAY_DATE` formatting matches the API's expectation.

### `skill-tune-ollama`
**Goal:** Adjust the quality or format of AI summaries.
1. Locate the `summarize_with_links` function.
2. Modify the `prompt` variable to change the "persona" or formatting constraints.
3. If the model is too slow, suggest changing `OLLAMA_MODEL_NAME` in `.env`.
4. Ensure the output is still valid HTML for Telegram (e.g., `<b>` instead of `**`).
