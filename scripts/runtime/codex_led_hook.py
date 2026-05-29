#!/usr/bin/env python3
"""Codex lifecycle hook entrypoint for LED state changes."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent
REQUEST_FILE = ROOT / "led-request"
LOG_FILE = ROOT / "logs" / "led-hook.log"


EVENT_STATE = {
    "UserPromptSubmit": "thinking",
    "PreToolUse": "working",
    "PermissionRequest": "waiting",
    "Stop": "done",
}


def append_log(message: str) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with LOG_FILE.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] {message}\n")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        append_log(f"invalid hook payload: {exc}")
        return 0

    event_name = str(payload.get("hook_event_name", ""))
    state = EVENT_STATE.get(event_name)
    if not state:
        append_log(f"ignored event={event_name!r}")
        return 0

    REQUEST_FILE.write_text(f"{state}\n", encoding="utf-8")
    append_log(f"event={event_name} state={state} turn={payload.get('turn_id', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
