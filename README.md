# Claude Limits

See how much of your Claude plan you have used, and what your Claude Code sessions are doing, on an AWTRIX NG clock. A pixel Clawd on the left gets more tired the closer you get to your limit.

> **Unofficial fan project, not affiliated with or endorsed by Anthropic.**

![Clawd in every mood](preview/clawd-all.png)

## What you need

- A Claude subscription (Pro, Max or Ultra). Claude Code reports usage limits only for these plans, not for API keys.
- Claude Code, in the desktop app or in a terminal. Tested with Claude Code 2.1.331.
- A Ulanzi TC002 clock with the AWTRIX NG firmware. Tested with AWTRIX NG 1.3.0.
- The clock and your computer in the same local network.

The project has two parts. A script on the clock draws everything. A mod in Claude Code, `quotacrab-awtrix`, reads your usage and the state of your sessions and sends them to the clock. The clock only gets data while Claude Code runs.

## What the clock shows

Clawd's mood follows your usage: relaxed below 25 %, content from 25 %, concentrated from 50 %, sweating from 75 % and asleep from 95 %. While Claude is working in one of your sessions, a white dot runs above his head.

Each time the app comes up, Clawd first walks in from the right to his place. Then the clock shows these pages, 6 seconds each by default. With the setting **Each turn** on `one`, it shows only the next page each time:

| Page | What it shows | When it appears |
| --- | --- | --- |
| Waiting for you | the project and the title of the waiting session, Clawd with a blinking `!` (permission) or `?` (question or plan) | a session waits for you |
| 5h | percent used, time left and a bar | your plan has a 5-hour limit |
| 7d | percent used, time left and a bar with a pace dot | your plan has a weekly limit |
| Overview | both limits with thin bars | your plan has both limits |
| Project | one page per project: its name on top, the titles of its sessions running below | at least one session is running |
| Status | Clawd walks across the display with your last known usage and its time | no current data, if you turn this on |

On a project page, Clawd shows the state of the session whose title is passing the middle: working (a running dot), waiting for your permission (`!`), asking you something (`?`), done (a star) or stopped by an error or by you (`x x` eyes). Names and titles run at 4 characters per second. A project name that is too long runs through once and then stands at its start. A project page stays at least 6 seconds for each of its sessions, and longer until all its titles have run through once.

By default the bar and the percent are green, turn yellow at 75 % and red at 95 %, the same points at which Clawd starts to sweat and falls asleep. You can choose your own color for each of these stages. The blue dot on the 7d bar shows how much of the week has passed. If the filled part of the bar reaches past the dot, you are using your limit faster than the week goes by.

The app moves to the front of the rotation once when a limit reaches 75 % and once at 95 %, and each time a session starts waiting for you. After you approve a command, the "waiting for you" page stays until that command has finished, because Claude Code reports the approval only then.

A new session shows as `Session 1`, `Session 2` and so on until Claude Code has given it a title, usually after your second message. The clock shows up to 5 sessions across all projects. Two project folders with the same name share one page.

## Installation

### 1. Install the script on the clock

1. Open the clock's web UI and install **Claude Limits** from the AWTRIX Hub. You can also upload `script/ClaudeLimits.be` yourself on the **Scripts** tab.
2. On the **Apps** tab, note the name the app got, usually `ClaudeLimits`. The mod needs this name.

### 2. Install the mod in Claude Code

In the desktop app, click **+** next to the prompt box, choose **Plugins**, then **Add marketplace** with `marcomarkl/quotacrab`, then **Add plugin**.

At the prompt of a terminal session:

```
/plugin install quotacrab-awtrix --marketplace marcomarkl/quotacrab
```

From a shell:

```bash
claude plugin install quotacrab-awtrix --marketplace marcomarkl/quotacrab
```

During the installation, enter these settings:

| Setting | Default | What it does |
| --- | --- | --- |
| Clock address | none | The IP address or host name of your clock, for example `192.168.1.50` or `awtrix.local`. Nothing is sent until you enter one. |
| App name on the clock | `ClaudeLimits` | The name from the **Apps** tab. |

To change a setting later, pass the new value from a shell. Settings you leave out keep their values:

```bash
echo '{"clock_address": "192.168.1.60"}' | claude plugin configure quotacrab-awtrix@quotacrab --values-stdin
```

If macOS asks whether Claude may find devices on your local network, allow it. Otherwise the mod cannot reach the clock. A fixed IP address for the clock in your router keeps the connection working after the router restarts.

The first values appear on the clock after the first answer in a Claude Code session, usually within 30 seconds.

### 3. Adjust the app on the clock

On the clock's **Apps** tab, press **⚙** in the row of Claude Limits. The settings come in groups, one per page, after a general group. Every number of seconds goes from 3 to 30.

| Group | Setting | Default | What it does |
| --- | --- | --- | --- |
| General | Language | English | Labels `5h` and `7d`, or `5H` and `7T` in German. |
| General | Each turn | `all` | `all` shows every page that is on each time the app comes up. `one` shows only the next page, so each turn brings a different one. A session waiting for you still comes first. Works only with the page change `auto`. |
| General | Page change | `auto` | `auto` changes pages on its own. `knob` changes them when you turn the knob left or right. Pressing the knob still sets brightness and volume. |
| General | Intro animation | on | Clawd walks in each time the app comes up. |
| Waiting for you | Seconds | 6 | How long the page stays, longer until its title has run through once. |
| 5-hour page, 7-day page, Overview | Show | on | Turns the page off. The overview appears only when your plan has both limits. |
| 5-hour page, 7-day page, Overview | Seconds | 6 | How long the page stays. |
| 5-hour page, 7-day page, Overview | 0 to 25 %, 25 to 50 %, 50 to 75 %, 75 to 95 %, 95 to 100 % | green, green, green, yellow, red | The color of the bar and the percent at each of Clawd's moods. Above 100 %, the color for 95 to 100 % applies. |
| 5-hour page, 7-day page, Overview | Bar background | dark grey | The part of the bar that is not filled. |
| 7-day page | Pace mark | blue | The dot that shows how much of the week has passed. |
| Project pages | Show | on | Turned off, the clock shows no project pages. The dot above Clawd and the "waiting for you" page stay. |
| Project pages | Seconds per session | 6 | A project page stays this long for each of its sessions, longer until its name and titles have run through once. |
| Status page | Without current data | `hide` | `hide` removes the app from the rotation. `status` shows Clawd walking with your last known usage. |
| Status page | Seconds | 6 | How long the status page stays. |

## Keep Ulanzi's own firmware

Without AWTRIX NG, a TC002 can show a simpler version: your sessions as full-screen Clawd scenes (see `preview/tc002-scenes.html`), without usage limits or settings. Tested with Ulanzi firmware V1.0.17_2.0.4.

1. Run `python3 tools/ulanzi-bridge.py <clock-address>` on your computer and leave it running. It needs only Python 3.
2. Install the mod as above, with `127.0.0.1:8787` as the clock address, and restart Claude Code.

Clawd shares the rotation with your other custom apps and comes to the front once each time a session starts waiting for you. Session titles go to the clock over plain HTTP.

## When nothing shows up

- Type `/clock-limits-status` in a Claude Code session. It shows the clock address, the last successful send, the last error and the limits Claude Code reports.
- An error 404 usually means the app name in the mod does not match the name on the clock's **Apps** tab.
- A timeout or a network error usually means a wrong clock address, a clock that is offline, or that macOS has not allowed access to the local network.
- "None yet" under reported limits means the session has not had its first answer yet.
- The app stays hidden while there is no current data. Claude Code has to run, and the last data is valid for 25 minutes.

## Privacy

The mod sends the data over plain HTTP in your local network, straight from your computer to the clock. It contains percentages, times, and for each session its state, the name of its project folder and its title. It contains nothing that identifies your account, and the session IDs stay on your computer. Anyone on your network who can open the clock's web UI can read the project names and session titles there.

## Update and remove

- Update the mod with `claude plugin update quotacrab-awtrix@quotacrab` and remove it with `claude plugin uninstall quotacrab-awtrix@quotacrab`. A restart of Claude Code applies the change.
- Update or remove the script in the clock's web UI.

## Inspired by

These projects gave ideas. No code was taken from them.

- [Date Progress](https://github.com/tidbyt/community/tree/main/apps/dateprogress) and [Year Progress](https://github.com/tidbyt/community/tree/main/apps/yearprogress) for Tidbyt show the share of time that has passed as a bar.
- [claude-meter](https://github.com/tolixx/claude-meter) compares the pace of usage with the time that has passed.
- [awtrix-claude-usage](https://github.com/f2daz/awtrix-claude-usage) shows Claude usage on an AWTRIX clock through the status line and MQTT.
- [WCAG 2.1, Use of Color](https://www.w3.org/WAI/WCAG21/Understanding/use-of-color.html): color is never the only signal, so every page also shows the number.

## For developers

The data format between mod and clock is described in [docs/data-interface.md](docs/data-interface.md). `tools/` holds the Clawd generator, a payload checker and a test that checks the script on a real clock.

## License

PolyForm Noncommercial 1.0.0, see [LICENSE](LICENSE). The license covers the code in this repository only. It does not cover Clawd or any trademark of Anthropic. Claude and Clawd belong to Anthropic.
