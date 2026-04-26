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

# --- FUNCTIONS ---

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
    2. DO NOT include intro text, 'Here is the summary', or concluding remarks.
    3. Use ONLY <b> and <a> tags.
    4. Ensure all HTML tags are properly closed.
    5. No Markdown, no hashtags, no thought blocks.

    Items:\n$data"

    if [[ "$is_sp500" == "true" ]]; then
        prompt="$prompt\n\nAfter the 5 bullets, add a section '<b>Market Outlook:</b>' followed by a brief prediction (Up/Down/Sideways) and reasoning."
    fi

    local payload
    payload=$(jq -n --arg model "$OLLAMA_MODEL_NAME" --arg prompt "$prompt" '{model: $model, prompt: $prompt, stream: false}')
    
    local response
    response=$(curl -s http://localhost:11434/api/generate -d "$payload" | jq -r '.response' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
    
    # Post-processing to ensure HTML safety and remove any stray thinking blocks
    # Uses perl for multi-line thought block removal and sed for bolding
    echo "$response" | \
        perl -0777 -pe 's/<thought>.*?<\/thought>//gs' | \
        sed -E 's/\*\*([^*]+)\*\*/<b>\1<\/b>/g' | \
        sed 's/^#.*$//g' | \
        grep -v "^$"
}

# --- MAIN EXECUTION ---

echo "🚀 Starting Daily Summary..."

# 1. School Menu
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
            
            # Skip if menu is not published or empty
            if [[ -n "$PROPER_CONTENT" ]] && ! echo "$PROPER_CONTENT" | grep -qi "not published"; then
                MENU_CONTENT=$(echo "$PROPER_CONTENT" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g' | sed 's/|#|/<b>/g; s/|@|/<\/b>/g')
                send_telegram "🍴 School Lunch Menu ($DISPLAY_DATE)" "$MENU_CONTENT"
            fi
        fi
    fi
else
    echo "📅 Weekend: Skipping School Menu."
fi

# 2. Weather & Allergy
WEATHER_RAW=$(curl -s "wttr.in/$USER_ZIP_CODE?format=%l:+%C+%t\nFeels+like:+%f\nWind:+%w")
POLLEN_RAW=$(curl -s "$URL_POLLEN" | grep -oP '(?<=<title>).*?(?=</title>)' | sed '1d' | head -n 1)
ALLERGENS_RAW=$(curl -s "$URL_POLLEN" | grep -oP '(?<=<description>).*?(?=</description>)' | sed '1d' | head -n 1 | sed 's/<!\[CDATA\[//g; s/\]\]>//g; s/&[^;]*;//g' | cut -d'.' -f1-2)
send_telegram "☀️ Weather & Allergy - $USER_ZIP_CODE" "$WEATHER_RAW\n\n<b>🤧 Allergy:</b> $POLLEN_RAW\n$ALLERGENS_RAW."

# 3. News Sections
declare -A FEEDS=( ["🇺🇸 US News"]="$URL_US_NEWS" ["🌐 Global News"]="$URL_GLOBAL_NEWS" ["📈 Market Update"]="$URL_MARKET_NEWS" )
for title in "${!FEEDS[@]}"; do
    DATA=$(fetch_rss_data "${FEEDS[$title]}")
    SUMMARY=$(summarize_with_links "$DATA" "false")
    send_telegram "$title" "$SUMMARY"
done

# 4. S&P 500 Deep-Dive
SP_DATA=$(fetch_rss_data "$URL_SP500")
SP_SUMMARY=$(summarize_with_links "$SP_DATA" "true")
send_telegram "📊 S&P 500 Deep-Dive" "$SP_SUMMARY"

echo "🏁 Done."
