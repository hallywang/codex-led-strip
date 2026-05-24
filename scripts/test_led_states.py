#!/usr/bin/env python3
"""Validate and optionally play all supported LED color/effect states."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "scripts" / "runtime"
sys.path.insert(0, str(RUNTIME))

from codex_led_notify import load_env_file  # noqa: E402
from ledctl import (  # noqa: E402
    COLOR_VALUES,
    EFFECT_MODES,
    build_action_commands,
    normalize_action_spec,
    write_commands,
)


def iter_color_specs() -> list[tuple[str, str]]:
    return [(name, f"color:{name}") for name in COLOR_VALUES]


def iter_effect_specs() -> list[tuple[str, str]]:
    return [(name, f"effect:{name}") for name in EFFECT_MODES]


def selected_specs(args: argparse.Namespace) -> list[tuple[str, str]]:
    specs: list[tuple[str, str]] = []
    if args.colors:
        specs.extend(iter_color_specs())
    if args.effects:
        specs.extend(iter_effect_specs())
    if args.custom:
        specs.extend((item, item) for item in args.custom)
    return specs


def validate_specs(specs: list[tuple[str, str]]) -> list[tuple[str, str, bytes]]:
    validated: list[tuple[str, str, bytes]] = []
    for label, spec in specs:
        normalized = normalize_action_spec(spec)
        commands = build_action_commands(normalized)
        if len(commands) != 1:
            raise ValueError(f"{spec!r} generated {len(commands)} commands, expected 1")
        validated.append((label, normalized, commands[0]))
    return validated


async def play_specs(args: argparse.Namespace, validated: list[tuple[str, str, bytes]]) -> None:
    led_args = argparse.Namespace(
        address=args.address or os.environ.get("CODEX_LED_ADDRESS"),
        name=args.name or os.environ.get("CODEX_LED_NAME", "ELK-BLEDOB"),
        timeout=args.timeout,
        characteristic=os.environ.get("CODEX_LED_CHARACTERISTIC"),
        delay=args.command_delay,
        init=True,
        verbose=args.verbose,
    )
    for index, (label, normalized, command) in enumerate(validated, start=1):
        print(f"[{index:02d}/{len(validated):02d}] {label}: {normalized}  {command.hex(' ')}")
        await write_commands(led_args, [command])
        await asyncio.sleep(args.pause)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Test codex-led-strip color/effect enumerations.")
    parser.add_argument("--env-file", type=Path, default=Path.home() / ".codex" / "codexled" / "led.env")
    parser.add_argument("--address", help="CoreBluetooth UUID. Defaults to CODEX_LED_ADDRESS from led.env.")
    parser.add_argument("--name", help="BLE name substring. Defaults to CODEX_LED_NAME from led.env.")
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--pause", type=float, default=1.2, help="Seconds to show each state when --run is set.")
    parser.add_argument("--command-delay", type=float, default=0.08)
    parser.add_argument("--custom", action="append", help="Extra state spec to validate/play, such as color:#00ff00 or effect:0x8a.")
    parser.add_argument("--only", choices=["colors", "effects", "all"], default="all")
    parser.add_argument("--run", action="store_true", help="Actually connect to the strip and play each state.")
    parser.add_argument("--direct-ble", action="store_true", help="Bypass the daemon and connect with bleak directly.")
    parser.add_argument("--request-file", type=Path, default=Path.home() / ".codex" / "codexled" / "led-request")
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    args.colors = args.only in {"colors", "all"}
    args.effects = args.only in {"effects", "all"}

    load_env_file(args.env_file)
    specs = selected_specs(args)
    validated = validate_specs(specs)
    for index, (label, normalized, command) in enumerate(validated, start=1):
        print(f"[{index:02d}/{len(validated):02d}] {label}: {normalized}  {command.hex(' ')}")

    if not args.run:
        print("dry-run ok. Add --run to play these states on the LED strip.")
        return 0

    if not args.direct_ble:
        args.request_file.parent.mkdir(parents=True, exist_ok=True)
        for index, (label, normalized, _command) in enumerate(validated, start=1):
            print(f"[{index:02d}/{len(validated):02d}] request {label}: {normalized}")
            args.request_file.write_text(f"action:{normalized}\n", encoding="utf-8")
            time.sleep(args.pause)
        return 0

    if not (args.address or os.environ.get("CODEX_LED_ADDRESS")):
        parser.error("CODEX_LED_ADDRESS is not set. Run setup first or pass --address.")
    asyncio.run(play_specs(args, validated))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
