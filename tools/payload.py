#!/usr/bin/env python3
"""Test data for the Claude Limits data interface.

The templates in schema/sample.json hold time offsets relative to "now". This tool
turns a template into a payload with absolute epoch seconds and checks payloads
against the interface the mod sends and the clock script reads.

  python3 tools/payload.py check
      Validates every template and a payload generated from each. Exit 0 when all pass.
  python3 tools/payload.py make <variant> [--pct WINDOW=VALUE ...] [--valid SECONDS]
                                [--reset WINDOW=SECONDS ...] [--measured-offset SECONDS]
      Prints {"limits": ...} for a PATCH. measuredAt increases with every call.
  python3 tools/payload.py sessions <variant>
      Prints {"sessions": ...} for a PATCH (v2), from sessions_variants.
  python3 tools/payload.py validate < body.json
      Checks a whole PATCH body ({"limits"?, "sessions"?}). Exit 1 when it does not match.

`check` also feeds every template of sessions_negative through the check and fails when
one of them passes.
"""
import argparse
import json
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "schema" / "sample.json"
STATE = pathlib.Path(os.environ.get("CLAUDE_LIMITS_STATE", pathlib.Path.home() / ".cache" / "claude-limits-last-measured"))
KINDS = ("five_hour", "seven_day")
TOP_KEYS = {"v", "measuredAt", "sentAt", "validUntil", "windows"}
SESSION_KEYS = {"v", "seq", "sentAt", "validUntil", "list"}
STATES = ("wait", "ask", "work", "fail", "done")  # also the order on the clock
MAX_SESSIONS = 5


def load_sample():
    data = json.loads(SAMPLE.read_text())
    if data.get("v") != 1:
        raise ValueError(f"sample.json: unknown version {data.get('v')!r}")
    return data


def load_templates():
    return load_sample()["variants"]


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def check_payload(payload, absolute=True):
    """Returns a list of problems; empty when the payload matches the interface."""
    problems = []
    keys = set(payload)
    expected = TOP_KEYS - ({"v"} if not absolute else set())
    if keys - TOP_KEYS:
        problems.append(f"unknown keys {sorted(keys - TOP_KEYS)}")
    if expected - keys:
        problems.append(f"missing keys {sorted(expected - keys)}")
    if absolute and payload.get("v") != 1:
        problems.append("v must be 1")
    for key in ("measuredAt", "sentAt", "validUntil"):
        if key in payload and not is_int(payload[key]):
            problems.append(f"{key} must be a whole number")
    if absolute and all(k in payload and is_int(payload[k]) for k in ("measuredAt", "sentAt", "validUntil")):
        if not payload["measuredAt"] <= payload["sentAt"] < payload["validUntil"]:
            problems.append("expected measuredAt <= sentAt < validUntil")
        if payload["sentAt"] < 1_700_000_000:
            problems.append("sentAt is not an epoch second")
    windows = payload.get("windows")
    if not isinstance(windows, dict) or not windows:
        problems.append("windows must be a non-empty object")
        return problems
    for kind, win in windows.items():
        if kind not in KINDS:
            problems.append(f"unknown window {kind!r}")
            continue
        if not isinstance(win, dict) or set(win) - {"pct", "resetsAt"} or "pct" not in win:
            problems.append(f"{kind}: expected pct and optional resetsAt")
            continue
        if not is_number(win["pct"]) or win["pct"] < 0 or round(win["pct"], 1) != win["pct"]:
            problems.append(f"{kind}: pct must be >= 0 with at most one decimal")
        if "resetsAt" in win and not is_int(win["resetsAt"]):
            problems.append(f"{kind}: resetsAt must be a whole number")
    return problems


def check_sessions(payload, absolute=True):
    """Problems of a `sessions` value; empty when it matches the interface."""
    problems = []
    if not isinstance(payload, dict):
        return ["sessions must be an object"]
    keys = set(payload)
    expected = SESSION_KEYS - (set() if absolute else {"v", "seq"})
    if keys - SESSION_KEYS:
        problems.append(f"unknown keys {sorted(keys - SESSION_KEYS)}")
    if expected - keys:
        problems.append(f"missing keys {sorted(expected - keys)}")
    if absolute and payload.get("v") != 1:
        problems.append("v must be 1")
    for key in ("seq", "sentAt", "validUntil"):
        if key in payload and not is_int(payload[key]):
            problems.append(f"{key} must be a whole number")
    if absolute and all(k in payload and is_int(payload[k]) for k in ("seq", "sentAt", "validUntil")):
        if payload["seq"] != payload["sentAt"] * 1000 and payload["seq"] // 1000 != payload["sentAt"]:
            problems.append("seq must be sentAt in milliseconds")
        if not payload["sentAt"] < payload["validUntil"]:
            problems.append("expected sentAt < validUntil")
        if payload["sentAt"] < 1_700_000_000:
            problems.append("sentAt is not an epoch second")
    entries = payload.get("list")
    if not isinstance(entries, list):
        return problems + ["list must be an array"]
    if len(entries) > MAX_SESSIONS:
        problems.append(f"at most {MAX_SESSIONS} entries, got {len(entries)}")
    ranks = []
    for i, e in enumerate(entries):
        if not isinstance(e, dict) or set(e) - {"id", "project", "title", "state", "since", "nr"} or not {"id", "state", "since"} <= set(e):
            problems.append(f"entry {i}: expected id, state, since and optional project, title and nr")
            continue
        if "nr" in e and not (is_int(e["nr"]) and 1 <= e["nr"] <= 99):
            problems.append(f"entry {i}: nr must be a whole number from 1 to 99")
        if not (isinstance(e["id"], str) and len(e["id"]) == 6 and e["id"].isascii() and e["id"].isalnum()):
            problems.append(f"entry {i}: id must be 6 ASCII letters or digits (never the raw session id)")
        if e["state"] not in STATES:
            problems.append(f"entry {i}: unknown state {e['state']!r}")
        else:
            ranks.append(STATES.index(e["state"]))
        if not is_int(e["since"]):
            problems.append(f"entry {i}: since must be a whole number")
        for field, longest in (("project", 40), ("title", 60)):
            value = e.get(field)
            if value is not None and not (isinstance(value, str) and 1 <= len(value) <= longest
                                          and all(" " <= c <= "~" for c in value) and value == value.strip()):
                problems.append(f"entry {i}: {field} must be 1 to {longest} printable ASCII characters")
    if ranks != sorted(ranks):
        problems.append("entries must be ordered wait, ask, work, fail, done")
    return problems


def make_sessions(template, now):
    sent = now + template["sentAt"]
    return {
        "v": 1,
        "seq": sent * 1000,
        "sentAt": sent,
        "validUntil": now + template["validUntil"],
        "list": [{**e, "since": now + e["since"]} for e in template["list"]],
    }


def next_measured(now):
    """measuredAt that grows with every call, so the script never drops a payload as older."""
    try:
        last = int(STATE.read_text())
    except (OSError, ValueError):
        last = 0
    value = max(now, last + 1)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(str(value))
    return value


def make(template, now, pct=None, reset=None, valid=None, measured_offset=0):
    measured = next_measured(now + measured_offset)
    sent = max(measured, now)
    payload = {
        "v": 1,
        "measuredAt": measured,
        "sentAt": sent,
        "validUntil": sent + (template["validUntil"] - template["sentAt"] if valid is None else valid),
        "windows": {},
    }
    for kind, win in template["windows"].items():
        out = {"pct": win["pct"]}
        if "resetsAt" in win:
            out["resetsAt"] = now + win["resetsAt"]
        payload["windows"][kind] = out
    for kind, value in (pct or {}).items():
        payload["windows"].setdefault(kind, {})["pct"] = value
    for kind, seconds in (reset or {}).items():
        payload["windows"].setdefault(kind, {"pct": 0})["resetsAt"] = now + seconds
    return payload


def pairs(items, cast):
    result = {}
    for item in items or []:
        key, _, value = item.partition("=")
        if key not in KINDS:
            raise SystemExit(f"unknown window {key!r}")
        result[key] = cast(value)
    return result


def cmd_check():
    failed = 0
    now = int(time.time())
    sample = load_sample()
    for name, template in sample["variants"].items():
        for label, payload, absolute in (
            ("template", template, False),
            ("generated", make(template, now), True),
        ):
            problems = check_payload(payload, absolute=absolute)
            print(f"{'ok  ' if not problems else 'FAIL'} {name} ({label}){': ' + '; '.join(problems) if problems else ''}")
            failed += bool(problems)
    for name, template in sample["sessions_variants"].items():
        for label, payload, absolute in (
            ("template", template, False),
            ("generated", make_sessions(template, now), True),
        ):
            problems = check_sessions(payload, absolute=absolute)
            print(f"{'ok  ' if not problems else 'FAIL'} sessions {name} ({label}){': ' + '; '.join(problems) if problems else ''}")
            failed += bool(problems)
    for name, template in sample["sessions_negative"].items():
        problems = check_sessions(make_sessions(template, now))
        print(f"{'ok  ' if problems else 'FAIL'} negative {name}: {'rejected, ' + problems[0] if problems else 'passed the check'}")
        failed += not problems
    return 1 if failed else 0


def cmd_validate(text):
    body = json.loads(text)
    problems = []
    if not isinstance(body, dict) or not body or set(body) - {"limits", "sessions"}:
        problems.append("body must hold limits and/or sessions, nothing else")
    else:
        if "limits" in body:
            problems += [f"limits: {p}" for p in check_payload(body["limits"])]
        if "sessions" in body:
            problems += [f"sessions: {p}" for p in check_sessions(body["sessions"])]
    print("ok" if not problems else "; ".join(problems))
    return 1 if problems else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    sub.add_parser("validate")
    ss = sub.add_parser("sessions")
    ss.add_argument("variant")
    mk = sub.add_parser("make")
    mk.add_argument("variant")
    mk.add_argument("--pct", action="append", help="WINDOW=VALUE, e.g. seven_day=80")
    mk.add_argument("--reset", action="append", help="WINDOW=SECONDS from now, e.g. seven_day=3600")
    mk.add_argument("--valid", type=int, help="seconds from sentAt to validUntil")
    mk.add_argument("--measured-offset", type=int, default=0)
    args = parser.parse_args()
    if args.command == "check":
        return cmd_check()
    if args.command == "validate":
        return cmd_validate(sys.stdin.read())
    if args.command == "sessions":
        variants = load_sample()["sessions_variants"]
        if args.variant not in variants:
            raise SystemExit(f"unknown variant {args.variant!r}, choose from {sorted(variants)}")
        print(json.dumps({"sessions": make_sessions(variants[args.variant], int(time.time()))}))
        return 0
    templates = load_templates()
    if args.variant not in templates:
        raise SystemExit(f"unknown variant {args.variant!r}, choose from {sorted(templates)}")
    payload = make(
        templates[args.variant], int(time.time()),
        pct=pairs(args.pct, float), reset=pairs(args.reset, int),
        valid=args.valid, measured_offset=args.measured_offset,
    )
    for win in payload["windows"].values():
        if float(win["pct"]).is_integer():
            win["pct"] = int(win["pct"])
    problems = check_payload(payload)
    if problems:
        raise SystemExit("payload does not match the interface: " + "; ".join(problems))
    print(json.dumps({"limits": payload}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
