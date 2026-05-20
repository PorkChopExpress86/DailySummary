#!/usr/bin/env bash
# Weather data functions for DailySummary

parse_weather_json() {
  local weather_file="$1"
  jq -r '.properties.periods[] | "- " + .name + ": " + .detailedForecast' "$weather_file"
}
