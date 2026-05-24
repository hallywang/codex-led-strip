#!/usr/bin/env python3
"""Persistent BLE worker for low-latency ELK-BLEDOB LED state changes."""

from __future__ import annotations

import argparse
import asyncio
import os
import time
from pathlib import Path

from codex_led_notify import load_env_file
from ledctl import (
    INIT_COMMAND,
    build_color_command,
    build_effect_command,
    pick_write_target,
    _import_bleak,
)


CODEX_HOME = Path.home() / ".codex"
DEFAULT_REQUEST = CODEX_HOME / "led-request"
DEFAULT_LOG = CODEX_HOME / "led-daemon.log"
DEFAULT_RAINBOW_MODE = "0x87"


def append_log(path: Path, message: str) -> None:
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] {message}\n")


def consume_request(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        request = path.read_text(encoding="utf-8").strip().lower()
    finally:
        path.unlink(missing_ok=True)
    return request or None


def command_for_request(request: str) -> bytes | None:
    if request in {"working", "start"}:
        return build_effect_command(int(os.environ.get("CODEX_LED_RAINBOW_MODE", DEFAULT_RAINBOW_MODE), 0))
    if request in {"done", "green"}:
        return build_color_command(0, 255, 0)
    return None


class LedSession:
    def __init__(self, log_path: Path):
        self.log_path = log_path
        self.client = None
        self.target = None
        self.client_cls, _scanner = _import_bleak()

    async def close(self) -> None:
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception as exc:
                append_log(self.log_path, f"disconnect error: {exc}")
        self.client = None
        self.target = None

    async def ensure_connected(self) -> None:
        if self.client is not None and self.client.is_connected and self.target is not None:
            return

        await self.close()
        address = os.environ.get("CODEX_LED_ADDRESS")
        if not address:
            raise RuntimeError("CODEX_LED_ADDRESS is not set")

        client = self.client_cls(address)
        await client.connect()
        target = await pick_write_target(client, os.environ.get("CODEX_LED_CHARACTERISTIC"))
        await client.write_gatt_char(target.uuid, INIT_COMMAND, response=target.response)
        self.client = client
        self.target = target
        append_log(self.log_path, f"connected {address} characteristic={target.uuid}")

    async def write(self, command: bytes) -> None:
        await self.ensure_connected()
        assert self.client is not None
        assert self.target is not None
        try:
            await self.client.write_gatt_char(self.target.uuid, command, response=self.target.response)
        except Exception:
            await self.close()
            await self.ensure_connected()
            assert self.client is not None
            assert self.target is not None
            await self.client.write_gatt_char(self.target.uuid, command, response=self.target.response)


async def run_daemon(request_path: Path, log_path: Path, interval: float) -> None:
    load_env_file()
    session = LedSession(log_path)
    append_log(log_path, "daemon started")
    try:
        await session.ensure_connected()
    except Exception as exc:
        append_log(log_path, f"initial connect skipped: {exc}")

    while True:
        request = consume_request(request_path)
        if request:
            command = command_for_request(request)
            if command is None:
                append_log(log_path, f"ignored unknown request {request!r}")
            else:
                start = time.monotonic()
                try:
                    await session.write(command)
                    elapsed = time.monotonic() - start
                    append_log(log_path, f"{request} ok elapsed={elapsed:.3f}s")
                except Exception as exc:
                    append_log(log_path, f"{request} error: {exc}")
                    await session.close()
        await asyncio.sleep(interval)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Persistent ELK-BLEDOB LED daemon.")
    parser.add_argument("--request", type=Path, default=DEFAULT_REQUEST)
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG)
    parser.add_argument("--interval", type=float, default=0.2)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        asyncio.run(run_daemon(args.request, args.log, args.interval))
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
