# Installed user systemd unit paths

The live user systemd units for this project are expected at:

- `/home/specter/.config/systemd/user/daily-summary.timer`
- `/home/specter/.config/systemd/user/daily-summary.service`

## Intended relationship to this repo

- The repo copies in `/home/specter/scripts/DailySummary/` are the source-of-truth files to edit.
- The installed copies under `~/.config/systemd/user/` are what `systemctl --user` actually loads.
- If the repo copy changes, the installed copy should be synced before relying on `daemon-reload`.

## Current intended behavior

- `daily-summary.timer` should trigger at `05:30:00` local time each day.
- `scripts/bash/daily_summary.sh` should generate the summary immediately for the Bash runtime.
- `scripts/bash/daily_summary.sh` should wait until `05:45` to send Telegram messages unless `FORCE_FLUSH=true`.

## Expected installed timer contents

```ini
[Unit]
Description=Run Daily News and Weather Summary at 5:30 AM for 5:45 AM delivery

[Timer]
OnCalendar=*-*-* 05:30:00
Persistent=true

[Install]
WantedBy=timers.target
```

## Expected installed service contents

```ini
[Unit]
Description=Daily News and Weather Summary
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
ExecStart=/bin/bash /home/specter/scripts/DailySummary/scripts/bash/daily_summary.sh
WorkingDirectory=/home/specter/scripts/DailySummary

[Install]
WantedBy=default.target
```

## After syncing installed units

```bash
systemctl --user daemon-reload
systemctl --user restart daily-summary.timer
systemctl --user status daily-summary.timer
systemctl --user list-timers daily-summary.timer
```
