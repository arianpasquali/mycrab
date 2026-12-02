# Working in this repository

## Check your change

```bash
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest
claude plugin test "$PWD/quotacrab-awtrix"   # when you change the mod
```

None of these needs a clock. `tools/script-test.py` needs a real AWTRIX NG clock and writes to it.

## Where things are

| Path | What it is |
| --- | --- |
| `src/quotacrab/sessions.py` | parses the mod's requests (do not trust them) and picks the pages |
| `src/quotacrab/scenes.py` | draws a page; `stage.py`, `font.py`, `clawd.py` are its tools |
| `src/quotacrab/player.py` | decides what to send and when; no threads, no sleeping |
| `src/quotacrab/clock.py`, `bridge.py` | HTTP to the clock; HTTP from the mod |
| `quotacrab-awtrix/` | the mod in Claude Code (TypeScript) |
| `script/` | the AWTRIX NG script (Berry) |
| `docs/data-interface.md` | the data format between mod and clock: the contract |
| `.impeccable.md` | design rules for the scenes |

## Rules

- Keep changes small enough for a person to review. Prefer removing code to adding it.
- No runtime dependencies in `src/`.
- The frame block in `script/*.be` and `preview/clawd-*.png` are generated. Change `src/quotacrab/clawd.py`, then run `uv run tools/clawd.py --write`.
- Scenes never flash and never draw folder names. Tests check both.
- Project names and titles stay out of the logs. The bridge listens on 127.0.0.1 only.
- The mod, the Berry script and `tools/` are marcomarkl's work and tested on hardware. Change them only for a reason, not for style.
- Keep `LICENSE` and its `Required Notice:` line.
- A mistake that happens twice gets a test or a lint rule.
- Say which checks you ran, and what you could not check (for example, how it looks on the clock).
