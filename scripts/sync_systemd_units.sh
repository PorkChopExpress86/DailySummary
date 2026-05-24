#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
USER_UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
RUNTIME="${1:-bash}"

install_units() {
    local source_dir="$1"
    shift
    mkdir -p "$USER_UNIT_DIR"
    for unit_name in "$@"; do
        install -m 0644 "$source_dir/$unit_name" "$USER_UNIT_DIR/$unit_name"
        echo "Installed $unit_name -> $USER_UNIT_DIR/$unit_name"
    done
}

case "$RUNTIME" in
    bash)
        install_units "$PROJECT_ROOT/ops/systemd/bash" \
            daily-summary.service \
            daily-summary.timer \
            daily-summary-tests.service \
            daily-summary-tests.timer
        systemctl --user daemon-reload
        systemctl --user reset-failed daily-summary.service daily-summary-tests.service 2>/dev/null || true
        systemctl --user enable daily-summary.timer daily-summary-tests.timer
        systemctl --user restart daily-summary.timer daily-summary-tests.timer
        ;;
    python)
        install_units "$PROJECT_ROOT/ops/systemd" \
            daily-summary-python.service \
            daily-summary-python.timer \
            daily-summary-python-tests.service \
            daily-summary-python-tests.timer
        systemctl --user daemon-reload
        systemctl --user reset-failed daily-summary-python.service daily-summary-python-tests.service 2>/dev/null || true
        systemctl --user enable daily-summary-python.timer daily-summary-python-tests.timer
        systemctl --user restart daily-summary-python.timer daily-summary-python-tests.timer
        ;;
    *)
        echo "Usage: $0 [bash|python]" >&2
        exit 1
        ;;
esac

echo
systemctl --user cat daily-summary.service 2>/dev/null || true
systemctl --user cat daily-summary.timer 2>/dev/null || true
systemctl --user cat daily-summary-tests.service 2>/dev/null || true
systemctl --user cat daily-summary-tests.timer 2>/dev/null || true
systemctl --user list-timers --all 'daily-summary*' --no-pager || true
