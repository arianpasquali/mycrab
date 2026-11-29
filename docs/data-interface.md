# Data interface

This page is for people who want to change the mod or the script, or feed the clock from somewhere else.

## The request

The mod sends what the clock lacks with `PATCH http://<clock>/api/v1/apps/<app>/data` and `Content-Type: application/json`. A body holds `limits`, `sessions` or both:

```json
{ "limits": { "v": 1, "measuredAt": 1795893277, "sentAt": 1795893307, "validUntil": 1795894807,
              "windows": { "seven_day": { "pct": 27, "resetsAt": 1796400000 } } },
  "sessions": { "v": 1, "seq": 1795893307000, "sentAt": 1795893307, "validUntil": 1795894027,
                "list": [ { "id": "k3x9qa", "state": "wait", "since": 1795893300 } ] } }
```

## `limits`

- All times are whole epoch seconds. `pct` has at most one decimal and can go above 100.
- `five_hour` and `seven_day` are optional. A window whose reset has passed is never sent.
- `validUntil` is 25 minutes after `sentAt`. Without a newer message, the clock hides the app after that.
- With nothing new, the mod sends the last value again every 10 minutes.
- Within one window (the same reset time), the mod never lowers the value. An idle session can still know an older, lower value from its last answer.

## `sessions`

- Up to 5 local Claude Code sessions, waiting before working before done.
- `state` is `wait` while a permission dialog or a question (`AskUserQuestion`) waits for the person, `work` while Claude works, and `done` when the turn has ended. Calls that auto mode's classifier decides do not count as waiting. A permission dialog of a subagent does.
- The mod keeps every open dialog of a session by tool name and input. `wait` ends when all of them are answered: the tool ran, failed or was denied. It also ends when the main loop sends its next request. An approved tool therefore counts as waiting until it has run.
- `nr` is the session's number on the clock, from 1 to 99: the lowest number no other running session uses, kept for the life of the session.
- `id` is 6 characters of a hash of the session ID. The raw ID never leaves the computer.
- A session that ends leaves a marker under its key for a day. The shared store has no compare-and-swap, so a write of another process can drop a key for a moment; the mod keeps an entry it saw in the last 3 minutes until it finds that marker, and writes its own entry again every minute.
- `name` is optional, sent while the mod setting **Send project names** is on (the default): up to 7 ASCII capital letters, digits, `-` or `_`.
- `seq` is `sentAt` in milliseconds. The script ignores a list with a lower `seq` than the one it already has.
- `validUntil` is 12 minutes after `sentAt`. The mod sends the list again every 5 minutes.

## Limits on sending

Every PATCH restarts the script on the clock. The mod therefore sends at most once every 10 seconds across all sessions, waits 30 seconds after a change in usage and 10 seconds after a change in a session's state, and takes along whatever else has changed. When a session ends, it sends right away.

## Keys the script keeps

The script stores `last` (the newest `limits` it took), `slast` (the newest `sessions`), `jump` and `wjump` (jumps already made), `page` (the page in knob mode), and `page0` and `pshift` (the shift of the automatic page order, so a page the app jumps to gets its full time). The mod never sends these keys.

## Tools

- [`schema/sample.json`](../schema/sample.json) holds templates with times relative to now, including invalid `sessions` examples.
- `python3 tools/payload.py check` checks every template. `python3 tools/payload.py validate < body.json` checks a request body.
- `python3 tools/clawd.py --write` draws every Clawd frame and writes them into the scripts and into `preview/`.
- `python3 tools/script-test.py <clock>` installs the script as `ClaudeLimitsTest` on a real clock, checks pages, colors, bars, paging, sessions, jumps and the status page from the clock's screen, and deletes the test app at the end. It takes about 10 minutes.
- `claude plugin test quotacrab-awtrix` runs the mod's tests.
