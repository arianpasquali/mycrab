# Mycrab

A pixel Clawd on your Ulanzi TC002 clock shows what your Claude Code sessions are doing. He builds while Claude works, knocks when Claude needs you, and sleeps when nothing is running. With the AWTRIX NG firmware he also shows how much of your Claude plan you have used.

> **Unofficial fan project, not affiliated with or endorsed by Anthropic.** Based on [quotacrab by marcomarkl](https://github.com/marcomarkl/quotacrab), who made the mod and the AWTRIX NG script. This version adds the bridge for Ulanzi's own firmware.

![Clawd's scenes on the TC002](preview/tc002-scenes.png)

## Choose your version

| | [Ulanzi's own firmware](#version-1-ulanzis-own-firmware) | [AWTRIX NG](#version-2-awtrix-ng) |
| --- | --- | --- |
| Change the clock's firmware | no | yes |
| Session states and titles | yes, as full-screen scenes | yes, as project pages |
| Plan usage (5 hours and week) | no | yes |
| Settings page and knob | no | yes |
| Runs on your computer | the mod and a small bridge | the mod |

## What you need

- A Ulanzi TC002 clock in the same local network as your computer. Tested with Ulanzi firmware V1.0.17_2.0.4 and with AWTRIX NG 1.3.0.
- Claude Code, in the desktop app or in a terminal. The AWTRIX NG version was tested with 2.1.331, the bridge with 2.1.334.
- For plan usage: a Claude subscription (Pro, Max or Ultra). Claude Code reports usage limits only for these plans, not for API keys.
- For the bridge: [uv](https://docs.astral.sh/uv/), which brings the right Python (3.12 or newer). The bridge itself needs no other packages.

Both versions use the same mod in Claude Code, `mycrab`. It reads the state of your sessions and your usage and sends them on. The clock only gets new data while Claude Code runs.

## Version 1: Ulanzi's own firmware

A bridge on your computer (`src/mycrab/`) takes the data from the same mod, draws the pictures and sends them to a TC002 that still runs Ulanzi's firmware. Nothing is flashed. Tested with firmware V1.0.17_2.0.4 on macOS.

It shows your sessions and your weekly limit, and has no settings page and no knob control.

| State | Scene |
| --- | --- |
| Working | Clawd taps a wall together, one brick per minute. A wall higher than 4 rows slides down for each new row. Time spent waiting for you does not count |
| Waiting for your permission | Clawd knocks on the glass beside a `!`, then the start of the session's title follows |
| Asking you something | Clawd holds up a `?` sign, then the start of the session's title follows |
| Done | Clawd with a happy face |
| Idle (done for over 5 minutes) | Clawd rests beside the lit house |
| Stopped by an error or by you | crossed eyes, a drop of sweat and a hole in the wall |
| No session | your last known week, dimmed, with Clawd asleep; without one, night and Clawd sleeps |
| All sessions idle, weekly limit known | your week, for 20 seconds every 10 minutes: Clawd stands on today above seven pieces, one per day. Cream is used, red is used ahead of today, the number is the part used |
| Two or more sessions | one page with a small Clawd per session, up to 5, instead of a page for each. A session that needs you still gets its own page |

From 1 December to 6 January Clawd wears a Santa hat, builds with presents, and snow falls. Finished sessions get a little tree.

Clawd shares the rotation with your other custom apps. Each page stays 20 seconds; the page of a session that needs you stays about 7. He comes to the front once each time a session starts waiting for you. A session without a title yet shows no title. Open `preview/tc002-scenes.html` in a browser to see the scenes move.

### Set it up

1. Get this repository and start the bridge with your clock's IP address. Leave it running:

   ```bash
   git clone https://github.com/arianpasquali/mycrab.git
   cd mycrab
   uv run mycrab-bridge 192.168.1.50
   ```

2. [Install the mod](#install-the-mod-in-claude-code) and enter `127.0.0.1:8787` as the clock address.
3. Restart every open Claude Code session. Sessions started before the mod was installed may not report.

Ctrl-C stops the bridge and removes Clawd from the clock. It does not start by itself when you log in, unless you set that up.

### Start it at login (macOS)

1. Install the bridge as a program of its own:

   ```bash
   uv tool install git+https://github.com/arianpasquali/mycrab
   ```

2. Save this as `~/Library/LaunchAgents/mycrab.plist`. Replace `YOU` and the clock's address:

   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
   <plist version="1.0">
   <dict>
     <key>Label</key><string>mycrab</string>
     <key>ProgramArguments</key>
     <array>
       <string>/Users/YOU/.local/bin/mycrab-bridge</string>
       <string>192.168.1.50</string>
     </array>
     <key>RunAtLoad</key><true/>
     <key>KeepAlive</key><true/>
     <key>ThrottleInterval</key><integer>30</integer>
     <key>StandardOutPath</key><string>/Users/YOU/Library/Logs/mycrab.log</string>
     <key>StandardErrorPath</key><string>/Users/YOU/Library/Logs/mycrab.log</string>
   </dict>
   </plist>
   ```

3. Stop a bridge that already runs, then start this one:

   ```bash
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/mycrab.plist
   ```

4. If the log says `No route to host`, allow it under **System Settings > Privacy & Security > Local Network**.

To update: `uv tool upgrade mycrab`, then `launchctl kickstart -k gui/$(id -u)/mycrab`. To stop: `launchctl bootout gui/$(id -u)/mycrab`.

### When something is wrong

- **The "No session" scene although Claude runs:** restart that Claude Code session and send a message. After a restart of the bridge it can take up to 5 minutes until open sessions show again.
- **No Clawd at all:** check that the bridge runs. It logs `clock:` and the reason when it cannot reach the clock.
- **An old picture stays:** the bridge was killed or the computer is off. Start the bridge again.
- **Slow clock or busy Wi-Fi:** in our test, an animated GIF and the clock's small font did not show right, so the bridge sends each step as its own picture. That is up to 5 small requests per second while something moves.

The bridge listens on your own computer only. The pictures, with the session titles, go to the clock over plain HTTP.

## Version 2: AWTRIX NG

A script on the clock draws everything. On the clock the app is called **Claude Limits**.

![Clawd in every mood](preview/clawd-all.png)

### What the clock shows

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

### Install the script on the clock

1. Open the clock's web UI and install **Claude Limits** from the AWTRIX Hub. You can also upload `script/ClaudeLimits.be` yourself on the **Scripts** tab.
2. On the **Apps** tab, note the name the app got, usually `ClaudeLimits`. The mod needs this name.

### Install the mod in Claude Code

Both versions need this step. If you have `quotacrab-awtrix` installed, remove it first, or both send to the clock: `claude plugin uninstall quotacrab-awtrix@quotacrab`.

In the desktop app, click **+** next to the prompt box, choose **Plugins**, then **Add marketplace** with `arianpasquali/mycrab`, then **Add plugin**.

At the prompt of a terminal session:

```
/plugin install mycrab --marketplace arianpasquali/mycrab
```

From a shell:

```bash
claude plugin install mycrab --marketplace arianpasquali/mycrab
```

During the installation, enter these settings:

| Setting | Default | What it does |
| --- | --- | --- |
| Clock address | none | The IP address or host name of your clock, for example `192.168.1.50` or `awtrix.local`. With the bridge: `127.0.0.1:8787`. Nothing is sent until you enter one. |
| App name on the clock | `ClaudeLimits` | The name from the **Apps** tab. |

To change a setting later, pass the new value from a shell. Settings you leave out keep their values:

```bash
echo '{"clock_address": "192.168.1.60"}' | claude plugin configure mycrab@arianpasquali --values-stdin
```

If macOS asks whether Claude may find devices on your local network, allow it. Otherwise the mod cannot reach the clock. A fixed IP address for the clock in your router keeps the connection working after the router restarts.

The first values appear on the clock after the first answer in a Claude Code session, usually within 30 seconds.

### Adjust the app on the clock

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

### When nothing shows up

- Type `/clock-limits-status` in a Claude Code session. It shows the clock address, the last successful send, the last error and the limits Claude Code reports.
- An error 404 usually means the app name in the mod does not match the name on the clock's **Apps** tab.
- A timeout or a network error usually means a wrong clock address, a clock that is offline, or that macOS has not allowed access to the local network.
- "None yet" under reported limits means the session has not had its first answer yet.
- The app stays hidden while there is no current data. Claude Code has to run, and the last data is valid for 25 minutes.

## Privacy

The mod sends the data over plain HTTP in your local network, straight from your computer to the clock. With the bridge, the mod's data stays on your computer, and the bridge sends only the finished pictures, session titles included. It contains percentages, times, and for each session its state, the name of its project folder and its title. It contains nothing that identifies your account, and the session IDs stay on your computer. Anyone on your network who can open the clock's web UI can read the project names and session titles there.

## Update and remove

- Update the mod with `claude plugin update mycrab@arianpasquali` and remove it with `claude plugin uninstall mycrab@arianpasquali`. A restart of Claude Code applies the change.
- With AWTRIX NG: update or remove the script in the clock's web UI.
- With the bridge: update with `git pull` and start it again. Stop it with Ctrl-C to remove Clawd from the clock.

## Inspired by

These projects gave ideas. No code was taken from them.

- [Date Progress](https://github.com/tidbyt/community/tree/main/apps/dateprogress) and [Year Progress](https://github.com/tidbyt/community/tree/main/apps/yearprogress) for Tidbyt show the share of time that has passed as a bar.
- [claude-meter](https://github.com/tolixx/claude-meter) compares the pace of usage with the time that has passed.
- [awtrix-claude-usage](https://github.com/f2daz/awtrix-claude-usage) shows Claude usage on an AWTRIX clock through the status line and MQTT.
- [WCAG 2.1, Use of Color](https://www.w3.org/WAI/WCAG21/Understanding/use-of-color.html): color is never the only signal, so every page also shows the number.

## For developers

The data format between mod and clock is described in [docs/data-interface.md](docs/data-interface.md). `tools/` holds the Clawd generator, a payload checker, and a test that checks the script on a real clock. `src/mycrab/` holds the bridge, `tests/` its tests. [AGENTS.md](AGENTS.md) has the commands and the rules for changes.

## License

PolyForm Noncommercial 1.0.0, see [LICENSE](LICENSE). The license covers the code in this repository only. It does not cover Clawd or any trademark of Anthropic. Claude and Clawd belong to Anthropic.
