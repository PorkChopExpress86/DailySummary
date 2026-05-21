#!/bin/bash

# Wrapper to run tests, summarize results with AI, and send to Telegram
# Scheduled weekly via systemd

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
ENV_FILE="$PROJECT_ROOT/.env"

if [[ -f "$ENV_FILE" ]]; then
    source "$ENV_FILE"
else
    echo "❌ Error: .env file not found."
    exit 1
fi

# Load common functions (send_telegram) by sourcing daily_summary.sh
# We can do this because of the main() guard added earlier
source "$SCRIPT_DIR/daily_summary.sh"

echo "🧪 Running Test Suite..."
TEST_OUTPUT=$("$PROJECT_ROOT/tests/test_daily_summary.sh" 2>&1)
TEST_EXIT_CODE=$?

if [[ $TEST_EXIT_CODE -eq 0 ]]; then
    STATUS="✅ ALL TESTS PASSED"
else
    STATUS="❌ TESTS FAILED"
fi

echo "🤖 Summarizing test results with $OLLAMA_MODEL_NAME..."

PROMPT="You are a QA Assistant. Summarize the following test execution report into a concise Telegram message. 
Highlight the status (Pass/Fail) and any specific failures if they exist.
Use <b>bold</b> for the status.
Report:
$TEST_OUTPUT"

PAYLOAD=$(jq -n --arg model "$OLLAMA_MODEL_NAME" --arg prompt "$PROMPT" '{model: $model, prompt: $prompt, stream: false}')
SUMMARY=$(curl -s http://localhost:11434/api/generate -d "$PAYLOAD" | jq -r '.response' | perl -0777 -pe 's/<thought>.*?<\/thought>//gs' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')

# Send to Telegram
send_telegram "🔬 Weekly Test Report: $STATUS" "$SUMMARY"

echo "🏁 Test report sent."
