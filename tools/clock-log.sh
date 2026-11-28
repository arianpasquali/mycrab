#!/bin/bash
# Logs the state of the Claude Limits app on an AWTRIX NG clock every 30 seconds,
# one JSON line per sample. Read-only: only GET requests to the clock.
#
# Usage (run it outside of Claude, so it keeps running when Claude is closed):
#   nohup tools/clock-log.sh <clock-address> <logfile> [app-name] >/dev/null 2>&1 &
# Stop it with: kill <pid>
set -u
CLOCK="${1:?clock address missing}"
LOG="${2:?log file missing}"
APP="${3:-ClaudeLimits}"
BASE="http://${CLOCK}/api/v1"

while true; do
  device=$(curl -fsS -m 5 "$BASE/device" 2>/dev/null || echo '{}')
  apps=$(curl -fsS -m 5 "$BASE/apps" 2>/dev/null || echo '[]')
  data=$(curl -fsS -m 5 "$BASE/apps/$APP/data" 2>/dev/null || echo '{}')
  /usr/bin/python3 -I -c '
import json, sys, time
app, device, apps, data = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
def load(s, d):
    try: return json.loads(s)
    except Exception: return d
device, apps, data = load(device, {}), load(apps, []), load(data, {})
entry = next((a for a in apps if isinstance(a, dict) and a.get("name") == app), {})
limits = data.get("limits") if isinstance(data, dict) else None
print(json.dumps({
    "t": int(time.time()),
    "currentApp": device.get("currentApp") if isinstance(device, dict) else None,
    "skipped": entry.get("skipped"),
    "error": entry.get("error"),
    "sentAt": (limits or {}).get("sentAt"),
    "measuredAt": (limits or {}).get("measuredAt"),
    "validUntil": (limits or {}).get("validUntil"),
    "windows": (limits or {}).get("windows"),
}))' "$APP" "$device" "$apps" "$data" >> "$LOG"
  sleep 30
done
