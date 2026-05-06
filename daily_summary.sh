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
NEWS_FEEDS_US="${NEWS_FEEDS_US:-https://feeds.npr.org/1001/rss.xml https://rss.nytimes.com/services/xml/rss/nyt/US.xml}"
NEWS_FEEDS_GLOBAL="${NEWS_FEEDS_GLOBAL:-https://feeds.npr.org/1004/rss.xml https://feeds.bbci.co.uk/news/world/rss.xml https://feeds.skynews.com/feeds/rss/world.xml}"
NEWS_FEEDS_MARKET="${NEWS_FEEDS_MARKET:-https://www.cnbc.com/id/100003114/device/rss/rss.html https://rss.nytimes.com/services/xml/rss/nyt/Business.xml https://www.marketwatch.com/rss/topstories}"
NEWS_FEEDS_SP500="${NEWS_FEEDS_SP500:-https://www.cnbc.com/id/20910258/device/rss/rss.html https://www.marketwatch.com/rss/marketpulse https://rss.nytimes.com/services/xml/rss/nyt/Economy.xml}"
URL_POLLEN="https://houstonpollen.com/feed/"

# Fast-mode Ollama defaults tuned for shorter daily summaries.
OLLAMA_NUM_CTX="${OLLAMA_NUM_CTX:-8192}"
OLLAMA_NUM_PREDICT="${OLLAMA_NUM_PREDICT:-160}"
OLLAMA_TEMPERATURE="${OLLAMA_TEMPERATURE:-0.2}"
OLLAMA_TOP_P="${OLLAMA_TOP_P:-0.8}"
OLLAMA_TOP_K="${OLLAMA_TOP_K:-10}"
NEWS_STORY_LIMIT="${NEWS_STORY_LIMIT:-5}"

# --- DEPENDENCY CHECK ---
for cmd in curl jq ollama perl; do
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

    if [[ ! -f "$LOG_FILE" ]]; then echo "[]" > "$LOG_FILE"; fi

    local tmp_log=$(mktemp)
    jq --arg title "$title" --arg content "$content" --arg ts "$timestamp" \
       '. += [{timestamp: ($ts|tonumber), title: $title, content: $content}]' "$LOG_FILE" > "$tmp_log" && mv "$tmp_log" "$LOG_FILE"
}

benchmark_steps_json() {
    local steps="{}"
    local step duration

    for step in "School Menu" "Weather & Allergy" "News: 🇺🇸 US News" "News: 🌐 Global News" "News: 📈 Market Update" "S&P 500"; do
        duration="${STEP_TIMES[$step]:-}"
        if [[ "$duration" =~ ^[0-9]+$ ]]; then
            steps=$(jq --arg step "$step" --argjson duration "$duration" '. + {($step): $duration}' <<< "$steps")
        fi
    done

    printf '%s' "$steps"
}

benchmark_content() {
    local total_duration="$1"
    local content="Total generation time: ${total_duration}s"
    local step duration

    for step in "School Menu" "Weather & Allergy" "News: 🇺🇸 US News" "News: 🌐 Global News" "News: 📈 Market Update" "S&P 500"; do
        duration="${STEP_TIMES[$step]:-not recorded}"
        content+="
$step: ${duration}s"
    done

    printf '%s' "$content"
}

log_benchmark_to_json() {
    local total_duration="$1"
    local timestamp=$(date +%s)
    local title="⏱️ Performance Benchmark"
    local content steps_json

    if [[ ! -f "$LOG_FILE" ]]; then echo "[]" > "$LOG_FILE"; fi

    content=$(benchmark_content "$total_duration")
    steps_json=$(benchmark_steps_json)

    local tmp_log=$(mktemp)
    jq --arg title "$title" \
       --arg content "$content" \
       --arg ts "$timestamp" \
       --argjson total "$total_duration" \
       --argjson steps "$steps_json" \
       '. += [{
           timestamp: ($ts|tonumber),
           title: $title,
           content: $content,
           total_duration_seconds: $total,
           step_times_seconds: $steps
       }]' "$LOG_FILE" > "$tmp_log" && mv "$tmp_log" "$LOG_FILE"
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
        echo "⏰ Waiting until 05:45 AM to send reports..."
        while [[ $(date +%H%M) -lt 0545 ]]; do
            sleep 30
        done
    fi

    echo "📤 Sending all reports in order..."
    for title in "${REPORT_ORDER[@]}"; do
        send_telegram "$title" "${REPORT_BUFFER[$title]}"
        log_to_json "$title" "${REPORT_BUFFER[$title]}"
        sleep 2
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

html_decode_basic() {
    sed -e 's/&apos;/'"'"'/g' \
        -e 's/&#39;/'"'"'/g' \
        -e 's/&quot;/"/g' \
        -e 's/&amp;/\&/g'
}

escape_html_text() {
    sed -e 's/&/\&amp;/g' \
        -e 's/</\&lt;/g' \
        -e 's/>/\&gt;/g' \
        -e 's/"/\&quot;/g'
}

sanitize_summary_text() {
    local text="$1"
    printf '%s' "$text" | \
        perl -0777 -pe 's/<thought>.*?<\/thought>//gs' | \
        sed -E 's/\*\*([^*]+)\*\*/<b>\1<\/b>/g' | \
        sed -E 's/<\/?a[^>]*>//g' | \
        escape_html_text | \
        sed -e 's/&lt;b&gt;/<b>/g' -e 's/&lt;\/b&gt;/<\/b>/g'
}

format_weather_section() {
    local weather_raw="$1"
    local pollen_raw="$2"
    local allergens_raw="$3"

    printf '%s\n\n<b>🤧 Allergy:</b> %s\n%s.' "$weather_raw" "$pollen_raw" "$allergens_raw"
}

fetch_rss_records() {
    local url="$1"
    local limit="${2:-$NEWS_STORY_LIMIT}"
    local data line title link desc count=0

    data=$(fetch_rss_data "$url")
    while IFS= read -r line; do
        [[ -z "$line" ]] && continue
        title=$(printf '%s' "$line" | sed -E 's/^TITLE: (.*) \| LINK: .* \| DESC: .*$/\1/' | html_decode_basic)
        link=$(printf '%s' "$line" | sed -E 's/^TITLE: .* \| LINK: ([^ ]+) \| DESC: .*$/\1/' | html_decode_basic)
        desc=$(printf '%s' "$line" | sed -E 's/^TITLE: .* \| LINK: .* \| DESC: (.*)$/\1/' | html_decode_basic)
        printf '%s\t%s\t%s\n' "$title" "$link" "$desc"
        ((count++))
        [[ "$count" -ge "$limit" ]] && break
    done <<< "$data"
}

fetch_combined_rss_records() {
    local limit="$1"
    shift
    local -a feed_urls=("$@")
    local -a feed_data=()
    local -a feed_positions=()
    local emitted=0 progress url i line key
    declare -A seen_links=()

    for url in "${feed_urls[@]}"; do
        feed_data+=("$(fetch_rss_records "$url" "$limit")")
        feed_positions+=(0)
    done

    while [[ "$emitted" -lt "$limit" ]]; do
        progress=0

        for i in "${!feed_data[@]}"; do
            line=$(printf '%s\n' "${feed_data[$i]}" | sed -n "$((feed_positions[$i] + 1))p")
            [[ -z "$line" ]] && continue
            feed_positions[$i]=$((feed_positions[$i] + 1))
            key=$(printf '%s' "$line" | cut -f2)
            [[ -n "${seen_links[$key]}" ]] && continue
            seen_links[$key]=1
            printf '%s\n' "$line"
            emitted=$((emitted + 1))
            progress=1
            [[ "$emitted" -ge "$limit" ]] && break
        done

        [[ "$progress" -eq 0 ]] && break
    done
}

fetch_section_records() {
    local feed_config="$1"
    local limit="${2:-$NEWS_STORY_LIMIT}"
    local -a feed_urls=()

    read -r -a feed_urls <<< "$feed_config"
    fetch_combined_rss_records "$limit" "${feed_urls[@]}"
}

build_ollama_payload() {
    local prompt="$1"

    jq -n \
        --arg model "$OLLAMA_MODEL_NAME" \
        --arg prompt "$prompt" \
        --argjson num_ctx "$OLLAMA_NUM_CTX" \
        --argjson num_predict "$OLLAMA_NUM_PREDICT" \
        --argjson temperature "$OLLAMA_TEMPERATURE" \
        --argjson top_p "$OLLAMA_TOP_P" \
        --argjson top_k "$OLLAMA_TOP_K" \
        '{
            model: $model,
            prompt: $prompt,
            stream: false,
            options: {
                num_ctx: $num_ctx,
                num_predict: $num_predict,
                temperature: $temperature,
                top_p: $top_p,
                top_k: $top_k
            }
        }'
}

summarize_records() {
    local records="$1"
    local is_sp500="$2"

    local prompt="You are a professional news curator. For each RSS item below, write exactly one concise 1-2 sentence summary.

    OUTPUT RULES:
    1. Return one summary per input item, in the same order.
    2. Do not include article titles, URLs, bullets, numbering, intro text, or conclusions.
    3. Use <b>...</b> only for rare emphasis. Do not use links or markdown.
    4. If an item is unclear, summarize the supplied description.

    Items:"

    local idx=1 title link desc
    while IFS=$'\t' read -r title link desc; do
        [[ -z "$title$link$desc" ]] && continue
        prompt="$prompt
$idx. TITLE: $title
DESC: $desc"
        ((idx++))
    done <<< "$records"

    if [[ "$is_sp500" == "true" ]]; then
        prompt="$prompt

After the summaries, add one final line starting with 'Market Outlook:' followed by a brief market outlook and reasoning."
    fi

    local payload
    payload=$(build_ollama_payload "$prompt")

    curl -s http://localhost:11434/api/generate -d "$payload" | \
        jq -r '.response // ""' | \
        perl -0777 -pe 's/<thought>.*?<\/thought>//gs' | \
        sed 's/^[[:space:]]*//;s/[[:space:]]*$//' | \
        grep -v "^$"
}

is_raw_url_block() {
    local text="$1"
    [[ "$text" =~ ^https?:// ]]
}

extract_market_outlook() {
    local summaries="$1"
    local outlook
    outlook=$(printf '%s\n' "$summaries" | grep -i '^Market Outlook:' | tail -n 1 | sed -E 's/^[Mm]arket [Oo]utlook:[[:space:]]*//')
    if [[ -n "$outlook" ]]; then
        sanitize_summary_text "$outlook"
    else
        printf 'Mixed signals across the latest S&amp;P 500 headlines; watch earnings, rates, and policy risk before making short-term moves.'
    fi
}

format_news_with_links() {
    local records="$1"
    local summaries="$2"
    local is_sp500="$3"
    local output="" idx=0 title link desc summary line
    local -a summary_lines=()

    if [[ -n "$summaries" ]] && ! is_raw_url_block "$summaries"; then
        while IFS= read -r line; do
            line=$(printf '%s' "$line" | sed -E 's/^[[:space:]]*[-*0-9.)]+[[:space:]]*//')
            [[ -z "$line" ]] && continue
            [[ "$line" =~ ^[Mm]arket[[:space:]][Oo]utlook: ]] && continue
            summary_lines+=("$line")
        done <<< "$summaries"
    fi

    while IFS=$'\t' read -r title link desc; do
        [[ -z "$title$link$desc" ]] && continue
        summary="${summary_lines[$idx]:-$desc}"
        title=$(printf '%s' "$title" | escape_html_text)
        link=$(printf '%s' "$link" | escape_html_text)
        summary=$(sanitize_summary_text "$summary")
        output+="- <a href=\"$link\">$title</a>
$summary
"
        ((idx++))
    done <<< "$records"

    if [[ "$is_sp500" == "true" ]]; then
        output+="
<b>Market Outlook:</b> $(extract_market_outlook "$summaries")"
    fi

    printf '%s\n' "$output" | sed '/^[[:space:]]*$/N;/^\n$/D'
}

summarize_with_links() {
    local data="$1"
    local is_sp500="$2"

    local prompt="You are a professional news curator. Review the following articles and select the TOP 5 most impactful and relevant stories.

    MANDATORY FORMAT FOR EACH STORY:
    - <a href=\"LINK\">ORIGINAL TITLE</a>
    Summary here with <b>bold</b> key terms.

    Example of required output:
    - <a href=\"https://npr.org/story1\">Global Markets Rally</a>
    Investors are seeing a <b>surge</b> in stock prices as inflation cools globally.
    - <a href=\"https://npr.org/story2\">New Tech Breakthrough</a>
    Scientists have developed a <b>quantum processor</b> that doubles existing speeds.

    CRITICAL RULES:
    1. Output EXACTLY 5 bullet points.
    2. Each bullet MUST have a clickable link using the <a href=\"...\">TITLE</a> tag.
    3. Each bullet MUST have a 1-2 sentence summary below it.
    4. NO intro text, NO thought blocks, NO markdown characters (like **).
    5. Ensure all HTML tags (<a> and <b>) are properly closed.

    Items:\n$data"

    if [[ "$is_sp500" == "true" ]]; then
        prompt="$prompt\n\nAfter the 5 stories, add a line starting with '<b>Market Outlook:</b>' followed by a brief prediction and reasoning."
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

    local WORK_DIR=$(mktemp -d)
    trap "rm -rf '$WORK_DIR'" EXIT

    # 1. School Menu
    local step_start=$(date +%s)
    DAY_OF_WEEK=$(date +%u)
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
    ALLERGENS_RAW=$(curl -s "$URL_POLLEN" | grep -oP '(?<=<description>).*?(?=</description>)' | sed 1d | head -n 1 | sed 's/<!\[CDATA\[//g; s/\]\]>//g; s/&[^;]*;//g' | cut -d. -f1-2)
    add_to_buffer "☀️ Weather & Allergy - $USER_ZIP_CODE" "$(format_weather_section "$WEATHER_RAW" "$POLLEN_RAW" "$ALLERGENS_RAW")"
    log_step_time "Weather & Allergy" $step_start

    # 3. News Sections (Parallel)
    NEWS_TITLES=("🇺🇸 US News" "🌐 Global News" "📈 Market Update")
    NEWS_FEED_GROUPS=("$NEWS_FEEDS_US" "$NEWS_FEEDS_GLOBAL" "$NEWS_FEEDS_MARKET")

    echo "📡 Fetching and summarizing news in parallel..."
    for i in "${!NEWS_TITLES[@]}"; do
        (
            local start=$(date +%s)
            RECORDS=$(fetch_section_records "${NEWS_FEED_GROUPS[$i]}" "$NEWS_STORY_LIMIT")
            SUMMARIES=$(summarize_records "$RECORDS" "false")
            format_news_with_links "$RECORDS" "$SUMMARIES" "false" > "$WORK_DIR/news_$i.txt"
            local end=$(date +%s)
            echo "News: ${NEWS_TITLES[$i]}|$((end - start))" >> "$WORK_DIR/timing.log"
        ) &
    done

    # 4. S&P 500 Deep-Dive (Parallel)
    (
        local start=$(date +%s)
        SP_RECORDS=$(fetch_section_records "$NEWS_FEEDS_SP500" "$NEWS_STORY_LIMIT")
        SP_SUMMARIES=$(summarize_records "$SP_RECORDS" "true")
        format_news_with_links "$SP_RECORDS" "$SP_SUMMARIES" "true" > "$WORK_DIR/sp500.txt"
        local end=$(date +%s)
        echo "S&P 500|$((end - start))" >> "$WORK_DIR/timing.log"
    ) &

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

    # Load timings
    if [[ -f "$WORK_DIR/timing.log" ]]; then
        while IFS='|' read -r step duration; do
            STEP_TIMES["$step"]=$duration
        done < "$WORK_DIR/timing.log"
    fi

    # --- PERFORMANCE SUMMARY ---
    local total_end=$(date +%s)
    local total_duration=$((total_end - total_start))
    echo "--------------------------------"
    echo "🏁 Generation Complete in ${total_duration}s"
    for step in "School Menu" "Weather & Allergy" "News: 🇺🇸 US News" "News: 🌐 Global News" "News: 📈 Market Update" "S&P 500"; do
        printf "%-25s: %ss\n" "$step" "${STEP_TIMES[$step]}"
    done
    echo "--------------------------------"

    flush_buffer
    log_benchmark_to_json "$total_duration"
    echo "🏁 Done."
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main
fi
