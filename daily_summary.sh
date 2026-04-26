#!/bin/bash

# --- CONFIGURATION ---
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$SCRIPT_DIR/.env"

if [[ -f "$ENV_FILE" ]]; then
    source "$ENV_FILE"
else
    echo "❌ Error: .env file not found at $ENV_FILE"
    exit 1
fi

# News RSS Feeds
URL_US_NEWS="https://feeds.npr.org/1001/rss.xml"
URL_GLOBAL_NEWS="https://feeds.npr.org/1004/rss.xml"
URL_MARKET_NEWS="https://www.cnbc.com/id/100003114/device/rss/rss.html"
URL_SP500="https://www.cnbc.com/id/20910258/device/rss/rss.html"
URL_POLLEN="https://houstonpollen.com/feed/"

# --- DEPENDENCY CHECK ---
for cmd in curl jq ollama; do
    if ! command -v $cmd &> /dev/null; then
        echo "❌ Error: '$cmd' is not installed."
        exit 1
    fi
done

# --- GLOBALS ---
declare -A REPORT_BUFFER
declare -a REPORT_ORDER
declare -A STEP_TIMES
LOG_FILE="$SCRIPT_DIR/history.json"

# --- FUNCTIONS ---

log_to_json() {
    local title="$1"
    local content="$2"
    local timestamp=$(date +%s)
    
    # Create file if not exists
    if [[ ! -f "$LOG_FILE" ]]; then echo "[]" > "$LOG_FILE"; fi
    
    # Append new entry
    local tmp_log=$(mktemp)
    jq --arg title "$title" --arg content "$content" --arg ts "$timestamp" \
       '. += [{timestamp: ($ts|tonumber), title: $title, content: $content}]' "$LOG_FILE" > "$tmp_log" && mv "$tmp_log" "$LOG_FILE"
}

cleanup_old_logs() {
    if [[ -f "$LOG_FILE" ]]; then
        local thirty_days_ago=$(date -d "30 days ago" +%s)
        local tmp_log=$(mktemp)
        jq --arg limit "$thirty_days_ago" 'map(select(.timestamp > ($limit|tonumber)))' "$LOG_FILE" > "$tmp_log" && mv "$tmp_log" "$LOG_FILE"
        echo "🧹 Cleaned up logs older than 30 days."
    fi
}

log_step_time() {
    local step_name="$1"
    local start_time="$2"
    local end_time=$(date +%s)
    local duration=$((end_time - start_time))
    STEP_TIMES["$step_name"]=$duration
    echo "⏱️  $step_name took ${duration}s"
}

add_to_buffer() {
    local title="$1"
    local content="$2"
    REPORT_BUFFER["$title"]="$content"
    REPORT_ORDER+=("$title")
}

send_telegram() {
    local header="$1"
    local body="$2"
    local message
    message=$(printf "<b>%s</b>\n\n%s" "$header" "$body")
    
    curl -s -X POST "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/sendMessage" \
        -d "chat_id=$TELEGRAM_CHAT_ID" \
        --data-urlencode "text=$message" \
        -d "parse_mode=HTML" \
        -d "disable_web_page_preview=true" > /dev/null
}

flush_buffer() {
    if [[ "$FORCE_FLUSH" == "true" ]]; then
        echo "⚡ Force Flush enabled: Sending reports immediately..."
    else
        echo "⏰ Waiting until 06:00 AM to send reports..."
        while [[ $(date +%H%M) -lt 0600 ]]; do
            sleep 30
        done
    fi

    echo "📤 Sending all reports in order..."
    for title in "${REPORT_ORDER[@]}"; do
        send_telegram "$title" "${REPORT_BUFFER[$title]}"
        log_to_json "$title" "${REPORT_BUFFER[$title]}"
        sleep 2 # Small delay between messages to ensure order and avoid rate limits
    done

    cleanup_old_logs
}

fetch_rss_data() {
    local url="$1"
    curl -A "Mozilla/5.0" -s "$url" | jq -R -s -r '
        split("<item>") | .[1:] | map(
            "TITLE: " + (match("<title>(.*?)</title>").captures[0].string | sub("<!\\[CDATA\\["; "") | sub("\\]\\]>"; "")) + 
            " | LINK: " + (match("<link>(.*?)</link>").captures[0].string) + 
            " | DESC: " + (match("<description>(.*?)</description>").captures[0].string | sub("<!\\[CDATA\\["; "") | sub("\\]\\]>"; "") | sub("<[^>]+>"; ""; "g") | sub("&[^;]+;"; ""; "g"))
        ) | .[:10] | join("\n")
    '
}

summarize_with_links() {
    local data="$1"
    local is_sp500="$2"
    
    local prompt="You are a professional news curator. Review the following articles and select the TOP 5 most impactful and relevant stories.
    For each of the 5 stories, provide a summary in this EXACT HTML format:
    - <a href=\"LINK\">ORIGINAL TITLE</a>
    Summary here with <b>bold</b> key terms.

    Example Output:
    - <a href=\"https://example.com/story1\">Global Markets Rally</a>
    Investors are seeing a <b>surge</b> in stock prices as inflation cools globally.
    - <a href=\"https://example.com/story2\">New Tech Breakthrough</a>
    Scientists have developed a <b>quantum processor</b> that doubles existing speeds.

    CRITICAL RULES:
    1. Output ONLY the 5 bullet points. 
    2. DO NOT include intro text, '\''Here is the summary'\'', or concluding remarks.
    3. Use ONLY <b> and <a> tags.
    4. Ensure all HTML tags are properly closed.
    5. No Markdown, no hashtags, no thought blocks.

    Items:\n$data"

    if [[ "$is_sp500" == "true" ]]; then
        prompt="$prompt\n\nAfter the 5 bullets, add a section '\''<b>Market Outlook:</b>'\'' followed by a brief prediction (Up/Down/Sideways) and reasoning."
    fi

    local payload
    payload=$(jq -n --arg model "$OLLAMA_MODEL_NAME" --arg prompt "$prompt" '{model: $model, prompt: $prompt, stream: false}')
    
    local response
    response=$(curl -s http://localhost:11434/api/generate -d "$payload" | jq -r '.response' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
    
    echo "$response" | \
        perl -0777 -pe 's/<thought>.*?<\/thought>//gs' | \
        sed -E 's/\*\*([^*]+)\*\*/<b>\1<\/b>/g' | \
        sed 's/^#.*$//g' | \
        grep -v "^$"
}

# --- MAIN EXECUTION ---

main() {
    local total_start=$(date +%s)
    echo "🚀 Starting Daily Summary Generation (Parallel Mode)..."

    # Create temporary work directory for parallel outputs
    local WORK_DIR=$(mktemp -d)
    trap "rm -rf '$WORK_DIR'" EXIT

    # 1. School Menu
    local step_start=$(date +%s)
    DAY_OF_WEEK=$(date +%u) # 1=Mon, 7=Sun
    if [[ "$DAY_OF_WEEK" -lt 6 ]]; then
        TODAY_DATE_API=$(date +%Y-%m-%d)
        TODAY_DATE_KEY=$(date +%-m/%-d/%Y)
        DISPLAY_DATE=$(date +"%A, %B %d, %Y")

        URL="https://webapis.schoolcafe.com/api/CalendarView/GetWeeklyMenuitems?SchoolId=$SCHOOL_CAFE_ID&ServingDate=$TODAY_DATE_API&ServingLine=$SCHOOL_SERVING_LINE&MealType=$SCHOOL_MEAL_TYPE"
        MENU_JSON=$(curl -s "$URL" -H "Accept: application/json")

        if [[ $? -eq 0 && -n "$MENU_JSON" && "$MENU_JSON" != "null" ]]; then
            HAS_MENU=$(echo "$MENU_JSON" | jq -r "has(\"$TODAY_DATE_KEY\")")
            if [[ "$HAS_MENU" == "true" ]]; then
                RAW_CONTENT=$(echo "$MENU_JSON" | jq -r ".\"$TODAY_DATE_KEY\" | to_entries | map(\"|#|\" + .key + \"|@|:\n\" + ([.value[] | \"- \" + .MenuItemDescription] | join(\"\n\"))) | join(\"\n\n\")")
                PROPER_CONTENT=$(echo "$RAW_CONTENT" | tr '[:upper:]' '[:lower:]' | sed -e 's/\b\(.\)/\u\1/g')
                
                if [[ -n "$PROPER_CONTENT" ]] && ! echo "$PROPER_CONTENT" | grep -qi "not published"; then
                    MENU_CONTENT=$(echo "$PROPER_CONTENT" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g' | sed 's/|#|/<b>/g; s/|@|/<\/b>/g')
                    add_to_buffer "🍴 School Lunch Menu ($DISPLAY_DATE)" "$MENU_CONTENT"
                fi
            fi
        fi
    fi
    log_step_time "School Menu" $step_start

    # 2. Weather & Allergy
    step_start=$(date +%s)
    WEATHER_RAW=$(curl -s "wttr.in/$USER_ZIP_CODE?format=%l:+%C+%t\nFeels+like:+%f\nWind:+%w")
    POLLEN_RAW=$(curl -s "$URL_POLLEN" | grep -oP '(?<=<title>).*?(?=</title>)' | sed 1d | head -n 1)
    ALLERGENS_RAW=$(curl -s "$URL_POLLEN" | grep -oP '(?<=<description>).*?(?=</description>)' | sed 1d | head -n 1 | sed 's/<!\[CDATA\[//g; s/\]\]>//g; s/&[^;]*;//g' | cut -d'.' -f1-2)
    add_to_buffer "☀️ Weather & Allergy - $USER_ZIP_CODE" "$WEATHER_RAW\n\n<b>🤧 Allergy:</b> $POLLEN_RAW\n$ALLERGENS_RAW."
    log_step_time "Weather & Allergy" $step_start

    # 3. News Sections (Parallel)
    NEWS_TITLES=("🇺🇸 US News" "🌐 Global News" "📈 Market Update")
    NEWS_URLS=("$URL_US_NEWS" "$URL_GLOBAL_NEWS" "$URL_MARKET_NEWS")

    echo "📡 Fetching and summarizing news in parallel..."
    for i in "${!NEWS_TITLES[@]}"; do
        (
            local start=$(date +%s)
            DATA=$(fetch_rss_data "${NEWS_URLS[$i]}")
            SUMMARY=$(summarize_with_links "$DATA" "false")
            echo "$SUMMARY" > "$WORK_DIR/news_$i.txt"
            local end=$(date +%s)
            echo "News: ${NEWS_TITLES[$i]}|$((end - start))" >> "$WORK_DIR/timing.log"
        ) &
    done

    # 4. S&P 500 Deep-Dive (Parallel)
    (
        local start=$(date +%s)
        SP_DATA=$(fetch_rss_data "$URL_SP500")
        SP_SUMMARY=$(summarize_with_links "$SP_DATA" "true")
        echo "$SP_SUMMARY" > "$WORK_DIR/sp500.txt"
        local end=$(date +%s)
        echo "S&P 500|$((end - start))" >> "$WORK_DIR/timing.log"
    ) &

    # Wait for all background AI tasks
    echo "⏳ Waiting for AI summaries to complete..."
    wait

    # Reassemble news in the correct order
    for i in "${!NEWS_TITLES[@]}"; do
        if [[ -f "$WORK_DIR/news_$i.txt" ]]; then
            add_to_buffer "${NEWS_TITLES[$i]}" "$(cat "$WORK_DIR/news_$i.txt")"
        fi
    done

    # Reassemble S&P 500
    if [[ -f "$WORK_DIR/sp500.txt" ]]; then
        add_to_buffer "📊 S&P 500 Deep-Dive" "$(cat "$WORK_DIR/sp500.txt")"
    fi

    # Load timings from parallel tasks
    while IFS='|' read -r step duration; do
        STEP_TIMES["$step"]=$duration
    done < "$WORK_DIR/timing.log"

    # --- PERFORMANCE SUMMARY ---
    local total_end=$(date +%s)
    local total_duration=$((total_end - total_start))
    echo "--------------------------------"
    echo "🏁 Generation Complete in ${total_duration}s"
    # Order for reporting times
    for step in "School Menu" "Weather & Allergy" "News: 🇺🇸 US News" "News: 🌐 Global News" "News: 📈 Market Update" "S&P 500"; do
        printf "%-25s: %ss\n" "$step" "${STEP_TIMES[$step]}"
    done
    echo "--------------------------------"

    # --- FLUSH ---
    flush_buffer

    echo "🏁 Done."
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main
fi
