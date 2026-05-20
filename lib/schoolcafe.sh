#!/usr/bin/env bash
# SchoolCafe menu functions for DailySummary

parse_schoolcafe_menu() {
  local menu_file="$1"
  jq -r '.menu[] | "- " + .item' "$menu_file"
}
