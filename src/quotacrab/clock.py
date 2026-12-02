"""The custom app interface of a TC002 with Ulanzi's own firmware."""

import http.client
import json
import urllib.request

from quotacrab.stage import HEIGHT, WIDTH, Pixels

APP = "quotacrab"
TIMEOUT_S = 8


class ClockError(Exception):
    """The clock could not be reached or refused a request."""


class Clock:
    def __init__(self, address: str) -> None:
        self._base = f"http://{address}/api"

    def show(self, pixels: Pixels, seconds: int) -> None:
        """Creates or updates the app. Does not bring it to the front."""
        self._post("custom", {"duration": seconds, "draw": [{"db": [0, 0, WIDTH, HEIGHT, pixels]}]})

    def bring_to_front(self) -> None:
        self._post("switchDiyApp", {})

    def remove(self) -> None:
        self._post("custom", {})

    def _post(self, path: str, body: dict[str, object]) -> None:
        request = urllib.request.Request(
            f"{self._base}/{path}?name={APP}",
            json.dumps(body).encode(),
            {"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
                answer = json.load(response)
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise ClockError(f"{path}: {error}") from error
        if not isinstance(answer, dict) or answer.get("code") != 200:
            raise ClockError(f"{path}: refused")
