#!/usr/bin/env python3
"""Control an ELK-BLEDOB / LotusLamp X LED strip over Bluetooth LE."""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from typing import Iterable


DEFAULT_DEVICE_NAME = "ELK-BLEDOB"
INIT_COMMAND = bytes.fromhex("7e 06 83 0f 20 0c 06 00 ef")

COLOR_VALUES = {
    "red": (255, 0, 0),
    "green": (0, 255, 0),
    "blue": (0, 0, 255),
    "yellow": (255, 255, 0),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
    "white": (255, 255, 255),
    "warm_white": (255, 180, 80),
    "orange": (255, 128, 0),
    "purple": (128, 0, 255),
    "pink": (255, 64, 160),
}

EFFECT_MODES = {
    "jump_rgb": 0x87,
    "jump_rgbycmw": 0x88,
    "gradient_rgb": 0x89,
    "gradient_rgbycmw": 0x8A,
    "gradient_r": 0x8B,
    "gradient_g": 0x8C,
    "gradient_b": 0x8D,
    "gradient_y": 0x8E,
    "gradient_c": 0x8F,
    "gradient_m": 0x90,
    "gradient_w": 0x91,
    "gradient_rg": 0x92,
    "gradient_rb": 0x93,
    "gradient_gb": 0x94,
    "blink_rgbycmw": 0x95,
    "blink_r": 0x96,
    "blink_g": 0x97,
    "blink_b": 0x98,
    "blink_y": 0x99,
    "blink_c": 0x9A,
    "blink_m": 0x9B,
    "blink_w": 0x9C,
}


def _require_byte(value: int, label: str) -> int:
    if not 0 <= value <= 255:
        raise ValueError(f"{label} must be in range 0..255")
    return value


def build_power_command(on: bool) -> bytes:
    return bytes.fromhex("7e 07 04 ff 00 01 02 01 ef" if on else "7e 07 04 00 00 00 02 01 ef")


def build_color_command(red: int, green: int, blue: int) -> bytes:
    red = _require_byte(red, "red")
    green = _require_byte(green, "green")
    blue = _require_byte(blue, "blue")
    return bytes([0x7E, 0x07, 0x05, 0x03, red, green, blue, 0x10, 0xEF])


def build_brightness_command(brightness: int) -> bytes:
    if not 1 <= brightness <= 100:
        raise ValueError("brightness must be in range 1..100")
    return bytes([0x7E, 0x04, 0x01, brightness, 0x01, 0xFF, 0x02, 0x01, 0xEF])


def build_effect_command(mode: int) -> bytes:
    if not 0x87 <= mode <= 0x9C:
        raise ValueError("mode must be in range 0x87..0x9c")
    return bytes([0x7E, 0x07, 0x03, mode, 0x03, 0xFF, 0xFF, 0x00, 0xEF])


def build_speed_command(speed: int) -> bytes:
    if not 1 <= speed <= 100:
        raise ValueError("speed must be in range 1..100")
    return bytes([0x7E, 0x07, 0x02, speed, 0xFF, 0xFF, 0xFF, 0x00, 0xEF])


def parse_effect_mode(value: str) -> int:
    normalized = value.strip().lower().replace("-", "_")
    if normalized in EFFECT_MODES:
        return EFFECT_MODES[normalized]
    return int(normalized, 0)


def parse_color_value(value: str) -> tuple[int, int, int]:
    normalized = value.strip().lower().replace("-", "_")
    if normalized in COLOR_VALUES:
        return COLOR_VALUES[normalized]
    if normalized.startswith("#") and len(normalized) == 7:
        return int(normalized[1:3], 16), int(normalized[3:5], 16), int(normalized[5:7], 16)
    parts = [part.strip() for part in normalized.replace(";", ",").split(",")]
    if len(parts) != 3:
        raise ValueError(f"unknown color {value!r}")
    return tuple(_require_byte(int(part, 0), "color channel") for part in parts)  # type: ignore[return-value]


def normalize_action_spec(spec: str) -> str:
    action = spec.strip().lower().replace(" ", "").replace("-", "_")
    if action in {"on", "off"}:
        return action
    if ":" not in action:
        if action in COLOR_VALUES or action.startswith("#"):
            action = f"color:{action}"
        elif action in EFFECT_MODES or action.startswith("0x"):
            action = f"effect:{action}"
    if ":" not in action:
        raise ValueError(f"unknown action {spec!r}; use color:<name|#rrggbb|r,g,b>, effect:<name|0x87..0x9c>, on, or off")

    kind, value = action.split(":", 1)
    if kind in {"color", "rgb"}:
        red, green, blue = parse_color_value(value)
        return f"color:{red},{green},{blue}"
    if kind in {"effect", "mode"}:
        mode = parse_effect_mode(value)
        if not 0x87 <= mode <= 0x9C:
            raise ValueError("effect mode must be in range 0x87..0x9c")
        return f"effect:0x{mode:02x}"
    raise ValueError(f"unknown action kind {kind!r}")


def build_action_commands(spec: str) -> list[bytes]:
    action = normalize_action_spec(spec)
    if action == "on":
        return [build_power_command(True)]
    if action == "off":
        return [build_power_command(False)]

    kind, value = action.split(":", 1)
    if kind == "color":
        red, green, blue = parse_color_value(value)
        return [build_color_command(red, green, blue)]
    if kind == "effect":
        return [build_effect_command(parse_effect_mode(value))]
    raise ValueError(f"unknown action {spec!r}")


@dataclass(frozen=True)
class WriteTarget:
    uuid: str
    response: bool


def _import_bleak():
    _ensure_macos_usage_descriptions()
    try:
        from bleak import BleakClient, BleakScanner
    except ImportError as exc:
        raise SystemExit("Missing dependency: run `python3 -m pip install -r requirements.txt` first.") from exc
    return BleakClient, BleakScanner


def _ensure_macos_usage_descriptions() -> None:
    if sys.platform != "darwin":
        return
    try:
        from Foundation import NSBundle
    except ImportError:
        return

    info = NSBundle.mainBundle().infoDictionary()
    reason = "Python needs Bluetooth access to scan for and control an ELK-BLEDOB LED strip."
    info["NSBluetoothAlwaysUsageDescription"] = reason
    info["NSBluetoothPeripheralUsageDescription"] = reason


def _device_name(device) -> str:
    return getattr(device, "name", None) or getattr(device, "local_name", None) or ""


async def scan_devices(timeout: float, name_filter: str | None) -> list:
    _, scanner = _import_bleak()
    devices = await scanner.discover(timeout=timeout)
    if not name_filter:
        return devices
    needle = name_filter.lower()
    return [device for device in devices if needle in _device_name(device).lower()]


async def find_device(address: str | None, name: str, timeout: float):
    if address:
        return address

    matches = await scan_devices(timeout=timeout, name_filter=name)
    if not matches:
        raise SystemExit(f"No BLE device found with name containing {name!r}. Is the app disconnected?")
    if len(matches) > 1:
        print("Multiple matching devices found; using the first one:", file=sys.stderr)
        for device in matches:
            print(f"  {device.address}  {_device_name(device) or '(no name)'}", file=sys.stderr)
    return matches[0]


def iter_write_targets(client) -> Iterable[WriteTarget]:
    for service in client.services:
        for char in service.characteristics:
            props = set(char.properties)
            if "write-without-response" in props:
                yield WriteTarget(char.uuid, response=False)
            elif "write" in props:
                yield WriteTarget(char.uuid, response=True)


async def pick_write_target(client, explicit_uuid: str | None) -> WriteTarget:
    if explicit_uuid:
        return WriteTarget(explicit_uuid, response=False)

    targets = list(iter_write_targets(client))
    if not targets:
        raise SystemExit("Connected, but no writable BLE characteristic was found. Run `services` to inspect UUIDs.")
    return targets[0]


async def write_commands(args: argparse.Namespace, commands: list[bytes]) -> None:
    client_cls, _ = _import_bleak()
    device = await find_device(args.address, args.name, args.timeout)
    async with client_cls(device) as client:
        target = await pick_write_target(client, args.characteristic)
        if args.verbose:
            print(f"Writing to characteristic {target.uuid} response={target.response}")
        if args.init:
            await client.write_gatt_char(target.uuid, INIT_COMMAND, response=target.response)
            await asyncio.sleep(args.delay)
        for command in commands:
            if args.verbose:
                print(command.hex(" "))
            await client.write_gatt_char(target.uuid, command, response=target.response)
            await asyncio.sleep(args.delay)


async def print_scan(args: argparse.Namespace) -> None:
    devices = await scan_devices(timeout=args.timeout, name_filter=args.name if args.match else None)
    for device in devices:
        print(f"{device.address}\t{_device_name(device) or '(no name)'}")


async def print_services(args: argparse.Namespace) -> None:
    client_cls, _ = _import_bleak()
    device = await find_device(args.address, args.name, args.timeout)
    async with client_cls(device) as client:
        for service in client.services:
            print(f"Service {service.uuid}")
            for char in service.characteristics:
                props = ",".join(char.properties)
                print(f"  Characteristic {char.uuid} [{props}]")


def parse_mode(value: str) -> int:
    return int(value, 0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Control an ELK-BLEDOB / LotusLamp X LED strip over macOS Bluetooth LE."
    )
    add_common_options(parser)
    parser.set_defaults(init=True)

    subparsers = parser.add_subparsers(dest="command", required=True)
    scan = subparsers.add_parser("scan", help="List nearby BLE devices.")
    add_common_options(scan)
    scan.add_argument("--match", action="store_true", help="Only show devices matching --name.")

    services = subparsers.add_parser("services", help="Print services and characteristics for the selected device.")
    add_common_options(services)
    on = subparsers.add_parser("on", help="Turn the strip on.")
    add_common_options(on)
    off = subparsers.add_parser("off", help="Turn the strip off.")
    add_common_options(off)

    color = subparsers.add_parser("color", help="Set a solid RGB color.")
    add_common_options(color)
    color.add_argument("red", type=int)
    color.add_argument("green", type=int)
    color.add_argument("blue", type=int)

    brightness = subparsers.add_parser("brightness", help="Set brightness from 1 to 100.")
    add_common_options(brightness)
    brightness.add_argument("value", type=int)

    effect = subparsers.add_parser("effect", help="Set effect mode, usually 0x87 through 0x9c.")
    add_common_options(effect)
    effect.add_argument("mode", type=parse_mode)

    speed = subparsers.add_parser("speed", help="Set effect speed from 1 to 100.")
    add_common_options(speed)
    speed.add_argument("value", type=int)
    return parser


def add_common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--name", default=DEFAULT_DEVICE_NAME, help="BLE device name substring to scan for.")
    parser.add_argument("--address", help="BLE address/CoreBluetooth UUID. Skips name scan when set.")
    parser.add_argument("--characteristic", help="Writable GATT characteristic UUID. Auto-detected by default.")
    parser.add_argument("--timeout", type=float, default=8.0, help="BLE scan timeout in seconds.")
    parser.add_argument("--delay", type=float, default=0.08, help="Delay between BLE writes in seconds.")
    parser.add_argument("--no-init", dest="init", action="store_false", help="Skip the initial connection command.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Print write target and command bytes.")


async def async_main(args: argparse.Namespace) -> None:
    if args.command == "scan":
        await print_scan(args)
    elif args.command == "services":
        await print_services(args)
    elif args.command == "on":
        await write_commands(args, [build_power_command(True)])
    elif args.command == "off":
        await write_commands(args, [build_power_command(False)])
    elif args.command == "color":
        await write_commands(args, [build_color_command(args.red, args.green, args.blue)])
    elif args.command == "brightness":
        await write_commands(args, [build_brightness_command(args.value)])
    elif args.command == "effect":
        await write_commands(args, [build_effect_command(args.mode)])
    elif args.command == "speed":
        await write_commands(args, [build_speed_command(args.value)])
    else:
        raise SystemExit(f"Unknown command: {args.command}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        asyncio.run(async_main(args))
    except ValueError as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
