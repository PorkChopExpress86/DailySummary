#!/bin/bash

# Test Runner for Daily Summary
# Usage: ./tests/test_daily_summary.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
FIXTURES="$PROJECT_ROOT/tests/fixtures"

# Load the script functions
# We use a mock .env to avoid loading real secrets
export TELEGRAM_BOT_TOKEN="mock_token"
export TELEGRAM_CHAT_ID="mock_chat_id"
export OLLAMA_MODEL_NAME="mock_model"
source "$PROJECT_ROOT/daily_summary.sh"

# --- TEST HELPERS ---

PASS_COUNT=0
FAIL_COUNT=0

assert_equals() {
    local expected="$1"
    local actual="$2"
    local msg="$3"
    if [[ "$expected" == "$actual" ]]; then
        echo "✅ PASS: $msg"
        ((PASS_COUNT++))
    else
        echo "❌ FAIL: $msg"
        echo "   Expected: $expected"
        echo "   Actual:   $actual"
        ((FAIL_COUNT++))
    fi
}

assert_contains() {
    local needle="$1"
    local haystack="$2"
    local msg="$3"
    if [[ "$haystack" == *"$needle"* ]]; then
        echo "✅ PASS: $msg"
        ((PASS_COUNT++))
    else
        echo "❌ FAIL: $msg"
        echo "   Could not find: $needle"
        echo "   In haystack:    $haystack"
        ((FAIL_COUNT++))
    fi
}

# --- MOCKS ---

# Mock curl to return fixtures
curl() {
    local url=""
    for arg in "$@"; do
        if [[ "$arg" == http* ]]; then url="$arg"; fi
    done

    if [[ "$url" == *"rss.xml"* ]]; then
        cat "$FIXTURES/rss_feed.xml"
    elif [[ "$url" == *"schoolcafe.com"* ]]; then
        cat "$FIXTURES/schoolcafe_menu.json"
    elif [[ "$url" == *"api/generate"* ]]; then
        cat "$FIXTURES/ollama_response.json"
    elif [[ "$url" == *"api.telegram.org"* ]]; then
        echo "{\"ok\":true}"
    else
        echo "Mock curl: Unexpected URL $url" >&2
        return 1
    fi
}

# Mock date to be a fixed Monday at 05:30 AM
date() {
    if [[ "$*" == "+%u" ]]; then echo "1"; fi # Monday
    if [[ "$*" == "+%Y-%m-%d" ]]; then echo "2026-04-27"; fi
    if [[ "$*" == "+%-m/%-d/%Y" ]]; then echo "4/27/2026"; fi
    if [[ "$*" == "+%A, %B %d, %Y" ]]; then echo "Monday, April 27, 2026"; fi
    if [[ "$*" == "+%H%M" ]]; then echo "0600"; fi # Force it to look like delivery time
}

# Mock sleep to avoid waiting
sleep() { :; }
log_step_time() { :; }
log_to_json() { :; }
cleanup_old_logs() { :; }

export -f curl date sleep log_step_time log_to_json cleanup_old_logs

# --- TEST CASES ---

test_fetch_rss() {
    echo "--- Testing fetch_rss_data ---"
    local output
    output=$(fetch_rss_data "http://example.com/rss.xml")
    assert_contains "TITLE: Test News Title 1" "$output" "Parsing Title 1"
    assert_contains "LINK: https://example.com/test1" "$output" "Parsing Link 1"
    assert_contains "DESC: This is a test description with HTML tags." "$output" "Parsing Description 1 and stripping HTML"
}

test_summarize_with_links() {
    echo "--- Testing summarize_with_links ---"
    local output
    output=$(summarize_with_links "some data" "false")
    assert_contains "Test News Title 1" "$output" "Ollama output contained"
    assert_contains "<b>bold</b>" "$output" "Markdown bold converted to HTML"
    if echo "$output" | grep -q "<thought>"; then
        echo "❌ FAIL: Thought block not stripped"
        ((FAIL_COUNT++))
    else
        echo "✅ PASS: Thought block stripped"
        ((PASS_COUNT++))
    fi
}

test_buffer_order() {
    echo "--- Testing Buffering & Flushing ---"
    # Reset globals
    REPORT_BUFFER=()
    REPORT_ORDER=()
    
    add_to_buffer "Section A" "Content A"
    add_to_buffer "Section B" "Content B"
    
    assert_equals "Section A" "${REPORT_ORDER[0]}" "First item in order"
    assert_equals "Section B" "${REPORT_ORDER[1]}" "Second item in order"
    
    # We mock send_telegram to verify it gets called in order
    local called_titles=()
    send_telegram() {
        called_titles+=("$1")
    }
    
    flush_buffer
    
    assert_equals "Section A" "${called_titles[0]}" "Flush sent Section A first"
    assert_equals "Section B" "${called_titles[1]}" "Flush sent Section B second"
}

# --- RUN TESTS ---

test_fetch_rss
test_summarize_with_links
test_buffer_order

echo "--------------------------------"
echo "Tests Completed: $((PASS_COUNT + FAIL_COUNT))"
echo "Success: $PASS_COUNT"
echo "Failures: $FAIL_COUNT"

if [[ $FAIL_COUNT -eq 0 ]]; then
    exit 0
else
    exit 1
fi
