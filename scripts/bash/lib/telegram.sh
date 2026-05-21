#!/usr/bin/env bash
# Telegram messaging functions for DailySummary

send_telegram_message() {
  local message="$1"
  local token="$TELEGRAM_BOT_TOKEN"
  local chat_id="$TELEGRAM_CHAT_ID"
  curl -s -X POST "https://api.telegram.org/bot${token}/sendMessage" \
    -d chat_id="$chat_id" \
    -d text="$message" \
    -d parse_mode="HTML"
}
