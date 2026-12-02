# Data interface

This page is for people who want to change the mod or the script, or feed the clock from somewhere else.

## The request

The mod sends what the clock lacks with `PATCH http://<clock>/api/v1/apps/<app>/data` and `Content-Type: application/json`. A body holds `limits`, `sessions` or both:

```json
{
  "limits": {
    "v": 1,
    "measuredAt": 1795893277,
    "sentAt": 1795893307,
    "validUntil": 1795894807,
    "windows": {
      "seven_day": {
        "pct": 27,
        "resetsAt": 1796400000
      }
    }
  },
  "sessions": {
    "v": 1,
    "seq": 1795893307000,
    "sentAt": 1795893307,
    "validUntil": 1795894027,
    "list": [
      {
        "id": "k3x9qa",
        "nr": 1,
        "state": "wait",
        "since": 1795893300,
        "project": "home-garden",
        "title": "Plan the watering schedule"
      }
    ]
  }
}
```

## `limits`

- All times are whole epoch seconds. `pct` has at most one decimal and can go above 100.
- `five_hour` and `seven_day` are optional. A window whose reset has passed is never sent.
- `validUntil` is 25 minutes after `sentAt`. Without a newer message, the clock hides the app after that.
- With nothing new, the mod sends the last value again every 10 minutes.
- Within one window (the same reset time), the mod never lowers the value. An idle session can still know an older, lower value from its last answer.

## `sessions`

- Up to 5 local Claude Code sessions across all projects, ordered by state (`wait`, `ask`, `work`, `fail`, `done`), then newest first.
- `state` is one of:
  - `wait`: a permission dialog waits for the person. Calls that auto mode's classifier decides do not count. A permission dialog of a subagent does.
  - `ask`: a question (`AskUserQuestion`) or a plan to approve (`ExitPlanMode`) waits for the person, and no permission dialog is open.
  - `work`: Claude works.
  - `fail`: the turn ended with `aborted` (the person pressed Esc), `refusal` or `error`, or the main agent hit an API error (`StopFailure`).
  - `done`: the turn ended normally.
- The mod keeps every open dialog of a session by tool name and input. `wait` and `ask` end when all of them are answered: the tool ran, failed or was denied. They also end when the main loop sends its next request. An approved tool therefore counts as waiting until it has run.
- `project` is the name of the session's project folder, exactly as written, at most 40 characters. `title` is the session's title, at most 60 characters. Both are printable ASCII: umlauts become `ae`, `oe`, `ue` and `ss`, other characters are dropped, and runs of white space become one space. Claude Code reports a title from the session's second prompt on; until then the entry has no `title`.
- `nr` is the session's number on the clock, from 1 to 99: the lowest number no other running session uses, kept for the life of the session.
- `id` is 6 characters of a hash of the session ID. The raw ID never leaves the computer.
- A session that ends leaves a marker under its key for a day. The shared store has no compare-and-swap, so a write of another process can drop a key for a moment; the mod keeps an entry it saw in the last 3 minutes until it finds that marker, and writes its own entry again every minute.
- `seq` is `sentAt` in milliseconds. The script ignores a list with a lower `seq` than the one it already has.
- `validUntil` is 12 minutes after `sentAt`. The mod sends the list again every 5 minutes.

## The bridge for Ulanzi's own firmware

The bridge (`src/mycrab/`) takes the same request on `127.0.0.1:8787` and answers 400 to a malformed body. It uses `sessions` and `activity` and ignores `limits`. `done` becomes idle 5 minutes after `since`. The pictures go to `POST http://<clock>/api/custom?name=mycrab` as a 52x16 bitmap. When a session starts waiting, the bridge calls `POST /api/switchDiyApp?name=mycrab` once.

## `activity`, for the bridge only

While Claude works, the mod also tells the bridge what it does right now, in a request of its own. It sends this to `127.0.0.1` or `localhost` only.

```json
{
  "activity": {
    "id": "k3x9qa",
    "kind": "read",
    "at": 1795893307000
  }
}
```

- `id` is the session's `id`. `at` is in milliseconds; the bridge ignores a report older than the one it has.
- `kind` is `think`, `read`, `search`, `edit`, `run`, `web`, `delegate`, or `other` (the hammer). The mod sends it only when it changes. Subagents are not reported.
- Thoughts, answers, file names and commands are never sent.

## Limits on sending

When the clock address is `127.0.0.1` or `localhost` (the bridge), the wait after a state change and the pause between sends are 1 second.

Every PATCH restarts the script on the clock. For any other address, the mod therefore sends at most once every 10 seconds across all sessions, waits 30 seconds after a change in usage and 10 seconds after a change in a session's state, and takes along whatever else has changed. When a session ends, it sends right away.

## What the script makes of it

The script groups the sessions by `project`. An entry without `project` uses `name` (sent by mods before 0.3.0), and without either it is `Session <nr>`. An entry without `title` shows as `Session <nr>`.

## Keys the script keeps

The script stores `last` (the newest `limits` it took), `slast` (the newest `sessions`), `jump` and `wjump` (jumps already made), `page` and `pstart` (the page in knob mode and when it started), `pshift` (the start of the automatic page order, so a page the app jumps to gets its full time), `intro0` (when the intro started), `shown` and `showdur` (the current appearance, `showdur` 0 once the app has left the display), and, with **Each turn** on `one`, `turn` (the page shown last in the rotation) and `pick` (the page of the running appearance). Every PATCH restarts the script, so the running titles take their position from these times. The mod never sends these keys, and none of them has the name of a setting.

## Tools

- [`schema/sample.json`](../schema/sample.json) holds templates with times relative to now, including invalid `sessions` examples.
- `python3 tools/payload.py check` checks every template. `python3 tools/payload.py validate < body.json` checks a request body.
- `uv run tools/clawd.py --write` draws every Clawd frame and writes them into the scripts and into `preview/`.
- `python3 tools/script-test.py <clock>` installs the script as `ClaudeLimitsTest` on a real clock, checks pages, colors, bars, the intro, the time of each view, the project pages, jumps and the status page from the clock's screen, and deletes the test app at the end. It takes about 12 minutes.
- `claude plugin test mycrab` runs the mod's tests.
