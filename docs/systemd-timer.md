# Daily Summary systemd timer

This project is intended to run the Daily Summary generation at `5:30 AM` every day and send the Telegram messages at `5:45 AM`.

## Intended behavior

- `daily-summary.timer` should trigger `daily-summary.service` at `05:30:00` local time every day.
- `daily-summary.service` should run the Python console entrypoint at `.venv/bin/daily-summary`.
- The Python pipeline should generate the report immediately after the timer starts it.
- If `FORCE_FLUSH` is not set to `true`, the script should wait to send messages until `05:45 AM`.
- Telegram delivery should happen at `05:45 AM`, assuming generation finishes before that time.

## Expected timer configuration

The timer unit should effectively be:

```ini
[Unit]
Description=Run Daily News and Weather Summary at 5:30 AM for 5:45 AM delivery

[Timer]
OnCalendar=*-*-* 05:30:00
Persistent=true

[Install]
WantedBy=timers.target
```

## Expected script send gate

The send gate in `BriefingPublisher.wait_until_schedule()` should wait until `0545` when `FORCE_FLUSH` is not enabled.

## Repo unit file location

Python unit files are stored under `ops/systemd/`.

## After updating systemd units

Sync the repo units into the live user-systemd directory before relying on `daemon-reload`:

```bash
.venv/bin/python scripts/sync_systemd_units.py
```

That script installs the repo Python units into `~/.config/systemd/user/`, reloads the user daemon, and enables/restarts the daily and weekly timers.

Verify the schedule:

```bash
systemctl --user status daily-summary.timer
systemctl --user status daily-summary-tests.timer
systemctl --user list-timers --all 'daily-summary*'
```
