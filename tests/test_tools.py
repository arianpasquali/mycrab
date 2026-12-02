"""The original author's tools still agree with the code they share."""

import os
import subprocess
import sys
from pathlib import Path

from quotacrab import clawd

ROOT = Path(__file__).resolve().parent.parent


def test_sample_payloads_match_the_interface(tmp_path: Path) -> None:
    env = {**os.environ, "CLAUDE_LIMITS_STATE": str(tmp_path / "state")}
    command = [sys.executable, "tools/payload.py", "check"]
    subprocess.run(command, cwd=ROOT, env=env, check=True, capture_output=True)


def test_the_clock_script_holds_the_current_frames() -> None:
    script = (ROOT / "script" / "ClaudeLimits.be").read_text()
    for name, (frames, _) in clawd.moods().items():
        for frame in frames:
            rows = ", ".join(f'"{"".join(row)}"' for row in frame)
            assert f"[{rows}]," in script, name
