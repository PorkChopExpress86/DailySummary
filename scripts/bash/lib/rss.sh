#!/usr/bin/env bash
# RSS feed parsing functions for DailySummary

parse_rss_feed() {
  local feed_file="$1"
  jq -r '.rss.channel.item[] | "- " + .title' "$feed_file"
}
