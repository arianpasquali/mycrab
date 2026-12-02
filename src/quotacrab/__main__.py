"""Command line: quotacrab-bridge <clock-address>."""

import argparse
import logging
import signal
import sys
import threading

from quotacrab import bridge
from quotacrab.clock import Clock


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="quotacrab-bridge",
        description="Shows your Claude Code sessions on a TC002 that runs Ulanzi's own firmware.",
        epilog=f"Set the mod's clock address to {bridge.HOST}:{bridge.PORT}.",
    )
    parser.add_argument("clock", help="the clock's address, for example 192.168.1.50")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    inbox, stop = bridge.Inbox(), threading.Event()
    try:
        server = bridge.make_server(inbox)
    except OSError as error:
        print(f"cannot listen on port {bridge.PORT}: {error}", file=sys.stderr)
        return 1

    def on_signal(*_: object) -> None:
        stop.set()
        inbox.changed.set()

    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, on_signal)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    logging.info("bridge on %s:%d, clock %s", bridge.HOST, bridge.PORT, args.clock)
    bridge.run(Clock(args.clock), inbox, stop)
    server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
