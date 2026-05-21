#!/usr/bin/env bash
# Environment variable loading and validation

load_env() {
  local env_file="${1:-.env}"
  if [[ -f "$env_file" ]]; then
    set -o allexport
    source "$env_file"
    set +o allexport
  else
    echo ".env file not found at $env_file. Please create one."
    exit 1
  fi
}

validate_env() {
  local missing=0
  for var in TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID OLLAMA_MODEL_NAME SCHOOL_CAFE_ID SCHOOL_SERVING_LINE SCHOOL_MEAL_TYPE USER_ZIP_CODE; do
    if [[ -z "${!var}" ]]; then
      echo "Missing required env var: $var"
      missing=1
    fi
  done
  if [[ $missing -eq 1 ]]; then
    exit 1
  fi
}
