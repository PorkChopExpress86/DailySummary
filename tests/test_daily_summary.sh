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
source "$PROJECT_ROOT/scripts/bash/daily_summary.sh"

# --- TEST HELPERS ---

PASS_COUNT=0
FAIL_COUNT=0
MOCK_OLLAMA_PAYLOAD=""
MOCK_HHMM_SEQUENCE=""
MOCK_HHMM_SEQUENCE_FILE=""
MOCK_SLEEP_CALLS=0
MOCK_WAIT_SLEEP_CALLS=0
MOCK_DELIVERY_SLEEP_CALLS=0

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

assert_not_contains() {
    local needle="$1"
    local haystack="$2"
    local msg="$3"
    if [[ "$haystack" != *"$needle"* ]]; then
        echo "✅ PASS: $msg"
        ((PASS_COUNT++))
    else
        echo "❌ FAIL: $msg"
        echo "   Unexpectedly found: $needle"
        echo "   In haystack:         $haystack"
        ((FAIL_COUNT++))
    fi
}

# --- MOCKS ---

# Mock curl to return fixtures
curl() {
    local url=""
    local capture_next_payload="false"
    local arg
    for arg in "$@"; do
        if [[ "$arg" == http* ]] || [[ "$arg" == wttr.in* ]]; then url="$arg"; fi
        if [[ "$capture_next_payload" == "true" ]]; then
            MOCK_OLLAMA_PAYLOAD="$arg"
            capture_next_payload="false"
        elif [[ "$arg" == "-d" ]]; then
            capture_next_payload="true"
        fi
    done

    if [[ "$url" == *"cnbc.xml"* ]]; then
        cat "$FIXTURES/cnbc_feed.xml"
    elif [[ "$url" == *"feed-b.xml"* ]]; then
        cat "$FIXTURES/rss_feed_alt.xml"
    elif [[ "$url" == *"rss.xml"* ]] || [[ "$url" == *"feed-a.xml"* ]]; then
        cat "$FIXTURES/rss_feed.xml"
    elif [[ "$url" == *"api.zippopotam.us/us/77040"* ]]; then
        cat "$FIXTURES/zippopotam_77040.json"
    elif [[ "$url" == *"api.weather.gov/points/29.8744,-95.5278"* ]]; then
        cat "$FIXTURES/weather_gov_points_77040.json"
    elif [[ "$url" == *"api.weather.gov/gridpoints/HGX/57,100/forecast"* ]]; then
        cat "$FIXTURES/weather_gov_forecast_77040.json"
    elif [[ "$url" == *"wttr.in"* ]]; then
        printf 'Houston: Sunny +75°F\nFeels like: +77°F\nWind: ↘ 5mph\n'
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

# Mock date to be a fixed Monday at 05:45 AM send time
date() {
    if [[ "$*" == "+%u" ]]; then echo "1"; fi # Monday
    if [[ "$*" == "+%s" ]]; then echo "1777296600"; fi
    if [[ "$*" == "+%Y-%m-%d" ]]; then echo "2026-04-27"; fi
    if [[ "$*" == "+%-m/%-d/%Y" ]]; then echo "4/27/2026"; fi
    if [[ "$*" == "+%A, %B %d, %Y" ]]; then echo "Monday, April 27, 2026"; fi
    if [[ "$*" == "+%H%M" ]]; then
        if [[ -n "$MOCK_HHMM_SEQUENCE_FILE" && -f "$MOCK_HHMM_SEQUENCE_FILE" ]]; then
            local next_value remaining_file
            if read -r next_value < "$MOCK_HHMM_SEQUENCE_FILE" && [[ -n "$next_value" ]]; then
                remaining_file=$(mktemp)
                tail -n +2 "$MOCK_HHMM_SEQUENCE_FILE" > "$remaining_file"
                mv "$remaining_file" "$MOCK_HHMM_SEQUENCE_FILE"
                echo "$next_value"
                return 0
            fi
        elif [[ -n "$MOCK_HHMM_SEQUENCE" ]]; then
            local next_value
            next_value="${MOCK_HHMM_SEQUENCE%% *}"
            echo "$next_value"
            return 0
        fi
        echo "0545"
    fi # Force it to look like delivery time
}

# Mock sleep to avoid waiting
sleep() {
    ((MOCK_SLEEP_CALLS++))
    if [[ "${1:-}" == "30" ]]; then
        ((MOCK_WAIT_SLEEP_CALLS++))
    else
        ((MOCK_DELIVERY_SLEEP_CALLS++))
    fi
}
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

test_fetch_rss_records_preserves_cnbc_item_pairing() {
    echo "--- Testing CNBC title/link pairing ---"
    local records first_line second_line
    records=$(fetch_rss_records "http://example.com/cnbc.xml" 2)
    first_line=$(printf '%s\n' "$records" | sed -n '1p')
    second_line=$(printf '%s\n' "$records" | sed -n '2p')

    assert_contains $'Trump says Iran will be bombed if they do not agree to a peace deal\thttps://www.cnbc.com/2026/05/06/iran-story.html' "$first_line" "First CNBC item keeps its own link"
    assert_contains $'Nvidia and Corning strike major optical fiber deal for AI\thttps://www.cnbc.com/2026/05/06/nvidia-story.html' "$second_line" "Second CNBC item keeps its own link"
}

test_fetch_combined_rss_records_round_robins_sources() {
    echo "--- Testing combined feed diversity ---"
    local records line1 line2 line3 line4
    records=$(fetch_combined_rss_records 4 "http://example.com/feed-a.xml" "http://example.com/feed-b.xml")
    line1=$(printf '%s\n' "$records" | sed -n '1p')
    line2=$(printf '%s\n' "$records" | sed -n '2p')
    line3=$(printf '%s\n' "$records" | sed -n '3p')
    line4=$(printf '%s\n' "$records" | sed -n '4p')

    assert_contains $'Test News Title 1\thttps://example.com/test1' "$line1" "Combined feed starts with source A first item"
    assert_contains $'Alt Source Title 1\thttps://alt.example.com/story1' "$line2" "Combined feed includes source B first item"
    assert_contains $'Test News Title 2\thttps://example.com/test2' "$line3" "Combined feed returns to source A second item"
    assert_contains $'Alt Source Title 2\thttps://alt.example.com/story2' "$line4" "Combined feed returns to source B second item"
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

test_format_news_from_ai_summaries() {
    echo "--- Testing deterministic news formatting with AI summaries ---"
    local records summaries output
    records=$(fetch_rss_records "http://example.com/rss.xml" 2)
    summaries=$'Summary with **bold** market context.\nSecond summary with <b>existing</b> emphasis.'
    output=$(format_news_with_links "$records" "$summaries" "false")

    assert_contains '<a href="https://example.com/test1">Test News Title 1</a>' "$output" "First title rendered as link"
    assert_contains "Summary with <b>bold</b> market context." "$output" "Markdown bold converted in summary"
    assert_contains '<a href="https://example.com/test2">Test News Title 2</a>' "$output" "Second title rendered as link"
    assert_contains "Second summary with <b>existing</b> emphasis." "$output" "Existing HTML bold preserved"
}

test_format_news_falls_back_when_ai_blank() {
    echo "--- Testing deterministic news fallback when AI is blank ---"
    local records output
    records=$(fetch_rss_records "http://example.com/rss.xml" 2)
    output=$(format_news_with_links "$records" "" "false")

    assert_contains '<a href="https://example.com/test1">Test News Title 1</a>' "$output" "Fallback first title rendered as link"
    assert_contains "This is a test description with HTML tags." "$output" "Fallback uses RSS description"
    assert_contains '<a href="https://example.com/test2">Test News Title 2</a>' "$output" "Fallback second title rendered as link"
}

test_format_sp500_rejects_raw_url_blocks() {
    echo "--- Testing S&P formatting rejects raw URL blocks ---"
    local records raw_ai output
    records=$(fetch_rss_records "http://example.com/rss.xml" 2)
    raw_ai=$'https://example.com/test1\nRaw Title\nRaw summary.\nhttps://example.com/test2\nRaw Title 2\nRaw summary 2.'
    output=$(format_news_with_links "$records" "$raw_ai" "true")

    assert_contains '<a href="https://example.com/test1">Test News Title 1</a>' "$output" "S&P first title rendered as link"
    assert_contains '<b>Market Outlook:</b>' "$output" "S&P includes market outlook"
    assert_not_contains $'https://example.com/test1\nRaw Title' "$output" "Raw URL/title block not sent directly"
}

test_log_benchmark_to_json() {
    echo "--- Testing benchmark JSON logging ---"
    local original_log_file="$LOG_FILE"
    LOG_FILE=$(mktemp)
    echo "[]" > "$LOG_FILE"

    STEP_TIMES=()
    STEP_TIMES["School Menu"]=1
    STEP_TIMES["Weather & Allergy"]=2
    STEP_TIMES["News: 🇺🇸 US News"]=3
    STEP_TIMES["News: 🌐 Global News"]=4
    STEP_TIMES["News: 📈 Market Update"]=5
    STEP_TIMES["S&P 500"]=6

    log_benchmark_to_json 9

    local title total us_time sp_time
    title=$(jq -r '.[0].title' "$LOG_FILE")
    total=$(jq -r '.[0].total_duration_seconds' "$LOG_FILE")
    us_time=$(jq -r '.[0].step_times_seconds["News: 🇺🇸 US News"]' "$LOG_FILE")
    sp_time=$(jq -r '.[0].step_times_seconds["S&P 500"]' "$LOG_FILE")

    assert_equals "⏱️ Performance Benchmark" "$title" "Benchmark title stored"
    assert_equals "9" "$total" "Total duration stored"
    assert_equals "3" "$us_time" "US News step duration stored"
    assert_equals "6" "$sp_time" "S&P step duration stored"

    rm -f "$LOG_FILE"
    LOG_FILE="$original_log_file"
}

test_build_ollama_payload_uses_fast_ollama_options() {
    echo "--- Testing Ollama fast-mode payload ---"
    local payload model num_ctx num_predict temperature top_p top_k think
    payload=$(build_ollama_payload "test prompt")

    model=$(jq -r '.model' <<< "$payload")
    num_ctx=$(jq -r '.options.num_ctx' <<< "$payload")
    num_predict=$(jq -r '.options.num_predict' <<< "$payload")
    temperature=$(jq -r '.options.temperature' <<< "$payload")
    top_p=$(jq -r '.options.top_p' <<< "$payload")
    top_k=$(jq -r '.options.top_k' <<< "$payload")
    think=$(jq -r '.think' <<< "$payload")

    assert_equals "$OLLAMA_MODEL_NAME" "$model" "Payload uses configured model"
    assert_equals "$OLLAMA_NUM_CTX" "$num_ctx" "Payload uses configured context size"
    assert_equals "$OLLAMA_NUM_PREDICT" "$num_predict" "Payload uses configured output cap"
    assert_equals "$OLLAMA_TEMPERATURE" "$temperature" "Payload uses configured temperature"
    assert_equals "$OLLAMA_TOP_P" "$top_p" "Payload uses configured top_p"
    assert_equals "$OLLAMA_TOP_K" "$top_k" "Payload uses configured top_k"
    assert_equals "true" "$think" "Payload enables thinking by default"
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

test_flush_buffer_waits_safely_through_leading_zero_times() {
    echo "--- Testing flush_buffer wait loop handles leading zero times ---"
    local called_titles=()
    local original_force_flush="${FORCE_FLUSH:-}"

    REPORT_BUFFER=()
    REPORT_ORDER=()
    MOCK_HHMM_SEQUENCE_FILE=$(mktemp)
    printf '0538\n0545\n' > "$MOCK_HHMM_SEQUENCE_FILE"
    MOCK_SLEEP_CALLS=0
    MOCK_WAIT_SLEEP_CALLS=0
    MOCK_DELIVERY_SLEEP_CALLS=0
    FORCE_FLUSH="false"

    add_to_buffer "Section A" "Content A"

    send_telegram() {
        called_titles+=("$1")
    }

    flush_buffer

    assert_equals "1" "$MOCK_WAIT_SLEEP_CALLS" "Flush waits once before reaching 05:45"
    assert_equals "1" "$MOCK_DELIVERY_SLEEP_CALLS" "Flush still uses delivery pacing after send"
    assert_equals "Section A" "${called_titles[0]}" "Flush still sends after wait completes"

    FORCE_FLUSH="$original_force_flush"
    rm -f "$MOCK_HHMM_SEQUENCE_FILE"
    MOCK_HHMM_SEQUENCE_FILE=""
}

test_weather_section_uses_real_newlines() {
    echo "--- Testing weather section newline formatting ---"
    local weather_content
    weather_content=$(format_weather_section "Houston: Sunny 75F" "Oak: High" "Grass and ragweed are elevated")

    assert_not_contains "\\n\\n" "$weather_content" "Weather section should not contain literal escaped newlines"
    assert_contains $'Houston: Sunny 75F\n\n<b>🤧 Allergy:</b> Oak: High\nGrass and ragweed are elevated.' "$weather_content" "Weather section uses real newlines"
}

test_fetch_weather_gov_forecast_uses_zip_77040() {
    echo "--- Testing Weather.gov forecast from ZIP ---"
    local output
    output=$(fetch_weather_gov_forecast "77040")

    assert_contains "📍 Jersey Village, TX" "$output" "Weather.gov report includes resolved location"
    assert_contains "<b>Today:</b> Chance Showers And Thunderstorms then Mostly Sunny, 88°F, Precip 40%, Wind SE 5 to 10 mph" "$output" "Weather.gov today period formatted"
    assert_contains "Heat index values as high as 96." "$output" "Weather.gov detailed forecast included"
    assert_contains "<b>Tonight:</b> Partly Cloudy, 74°F, Precip 10%, Wind SE 5 mph" "$output" "Weather.gov evening period formatted"
    assert_contains "<b>Monday:</b> Mostly Sunny then Slight Chance Showers And Thunderstorms, 90°F, Precip 20%, Wind S 5 to 10 mph" "$output" "Weather.gov next-day period formatted"
    assert_contains "<b>Monday Night:</b> Partly Cloudy, 75°F, Precip 0%, Wind S 5 mph" "$output" "Weather.gov null precipitation defaults to zero"
}

test_fetch_best_weather_report_falls_back_to_wttr() {
    echo "--- Testing weather fallback chain ---"
    local output
    output=$(fetch_best_weather_report "99999")

    assert_contains "Houston: Sunny +75°F" "$output" "Fallback uses wttr when ZIP geocoding fails"
}

test_normalize_url_key_strips_tracking_params() {
    echo "--- Testing canonical URL key normalization ---"
    local key
    key=$(normalize_url_key "https://Example.com/news/story/?utm_source=rss&at_medium=RSS&id=123#fragment")

    assert_equals "https://example.com/news/story?id=123" "$key" "Tracking params and fragments removed, stable params preserved"
}

test_apply_global_section_dedupe_respects_priority() {
    echo "--- Testing global cross-section dedupe priority ---"
    local -a records=("" "" "" "")
    local -a summaries=("" "" "" "")

    records[0]=$'Shared Story\thttps://example.com/same-story?utm_source=rss\tUS duplicate desc\nUS Unique\thttps://example.com/us-unique\tUS unique desc'
    records[1]=$'Shared Story\thttps://example.com/same-story?at_medium=RSS\tGlobal duplicate desc\nGlobal Unique\thttps://example.com/global-unique\tGlobal unique desc'
    records[2]=$'Same Headline Syndicated\thttps://market.example.com/story-1\tMarket dup-by-title desc\nMarket Unique\thttps://market.example.com/unique\tMarket unique desc'
    records[3]=$'Same Headline Syndicated\thttps://another.example.com/story-1\tSP dup-by-title desc\nSP Unique\thttps://sp.example.com/unique\tSP unique desc'

    summaries[0]=$'US duplicate summary\nUS unique summary'
    summaries[1]=$'Global duplicate summary\nGlobal unique summary'
    summaries[2]=$'Market duplicate-by-title summary\nMarket unique summary'
    summaries[3]=$'SP duplicate-by-title summary\nSP unique summary\nMarket Outlook: Stay selective.'

    apply_global_section_dedupe records summaries > /dev/null

    assert_not_contains $'Shared Story\thttps://example.com/same-story?utm_source=rss' "${records[0]}" "US duplicate removed when Global has priority"
    assert_contains $'US Unique\thttps://example.com/us-unique' "${records[0]}" "US unique story kept"
    assert_contains $'Shared Story\thttps://example.com/same-story?at_medium=RSS' "${records[1]}" "Global keeps shared story"

    assert_not_contains $'Same Headline Syndicated\thttps://another.example.com/story-1' "${records[3]}" "S&P duplicate-by-title removed after Market keeps it"
    assert_contains $'SP Unique\thttps://sp.example.com/unique' "${records[3]}" "S&P unique story kept"

    assert_equals "US unique summary" "${summaries[0]}" "US summaries re-aligned after duplicate removal"
    assert_not_contains "SP duplicate-by-title summary" "${summaries[3]}" "S&P dropped summary for removed duplicate"
    assert_contains "SP unique summary" "${summaries[3]}" "S&P keeps summary for retained story"
    assert_contains "Market Outlook: Stay selective." "${summaries[3]}" "S&P market outlook preserved"
}

# --- RUN TESTS ---

test_fetch_rss
test_fetch_rss_records_preserves_cnbc_item_pairing
test_fetch_combined_rss_records_round_robins_sources
test_summarize_with_links
test_format_news_from_ai_summaries
test_format_news_falls_back_when_ai_blank
test_format_sp500_rejects_raw_url_blocks
test_log_benchmark_to_json
test_build_ollama_payload_uses_fast_ollama_options
test_buffer_order
test_flush_buffer_waits_safely_through_leading_zero_times
test_weather_section_uses_real_newlines
test_fetch_weather_gov_forecast_uses_zip_77040
test_fetch_best_weather_report_falls_back_to_wttr
test_normalize_url_key_strips_tracking_params
test_apply_global_section_dedupe_respects_priority

echo "--------------------------------"
echo "Tests Completed: $((PASS_COUNT + FAIL_COUNT))"
echo "Success: $PASS_COUNT"
echo "Failures: $FAIL_COUNT"

if [[ $FAIL_COUNT -eq 0 ]]; then
    exit 0
else
    exit 1
fi
