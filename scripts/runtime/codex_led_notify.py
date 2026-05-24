#!/usr/bin/env python3
"""Small wrapper intended for Codex local notify hooks."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from ledctl import normalize_action_spec


ROOT = Path(__file__).resolve().parent
DEFAULT_RAINBOW_MODE = "0x8a"
DEFAULT_DONE_STATE = "color:green"
DEFAULT_ENV_FILE = ROOT / "led.env"


def load_env_file(path: Path = DEFAULT_ENV_FILE) -> None:
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def build_ledctl_args(state: str) -> list[str]:
    python_bin = os.environ.get("CODEX_LED_PYTHON", str(ROOT / ".venv" / "bin" / "python"))
    ledctl = str(ROOT / "ledctl.py")
    base = [python_bin, ledctl]

    address = os.environ.get("CODEX_LED_ADDRESS")
    characteristic = os.environ.get("CODEX_LED_CHARACTERISTIC")
    name = os.environ.get("CODEX_LED_NAME")

    if address:
        base.extend(["--address", address])
    elif os.environ.get("CODEX_LED_ALLOW_SCAN") != "1":
        raise SystemExit("CODEX_LED_ADDRESS is not set; skipping BLE scan for notify safety.")
    if characteristic:
        base.extend(["--characteristic", characteristic])
    if name:
        base.extend(["--name", name])

    normalized = state.lower()
    if normalized in {"working", "start", "started", "busy", "running"}:
        state_spec = os.environ.get(
            "CODEX_LED_WORKING_STATE",
            f"effect:{os.environ.get('CODEX_LED_RAINBOW_MODE', DEFAULT_RAINBOW_MODE)}",
        )
        return base + action_to_ledctl_args(state_spec)
    if normalized in {"done", "success", "complete", "completed", "finished"}:
        return base + action_to_ledctl_args(os.environ.get("CODEX_LED_DONE_STATE", DEFAULT_DONE_STATE))
    if normalized in {"off", "idle"}:
        return base + ["off"]
    raise SystemExit(f"Unknown notify state {state!r}. Use working, done, or off.")


def action_to_ledctl_args(spec: str) -> list[str]:
    action = normalize_action_spec(spec)
    if action in {"on", "off"}:
        return [action]
    kind, value = action.split(":", 1)
    if kind == "color":
        return ["color", *value.split(",")]
    if kind == "effect":
        return ["effect", value]
    raise SystemExit(f"Unknown LED action {spec!r}.")


def main(argv: list[str] | None = None) -> int:
    load_env_file()
    parser = argparse.ArgumentParser(description="Drive ELK-BLEDOB state changes from Codex notify hooks.")
    parser.add_argument("state", nargs="?", default="done", help="working, done, or off")
    args, _unknown = parser.parse_known_args(argv)

    try:
        command = build_ledctl_args(args.state)
    except SystemExit as exc:
        message = str(exc)
        if "CODEX_LED_ADDRESS" in message:
            print(message, file=sys.stderr)
            return 0
        raise
    completed = subprocess.run(command, cwd=ROOT)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
