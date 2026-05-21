#!/usr/bin/env bash
# HTML escaping and sanitization for Telegram

escape_html_text() {
  local text="$1"
  text="${text//&/&amp;}"
  text="${text//</&lt;}"
  text="${text//>/&gt;}"
  echo "$text"
}
