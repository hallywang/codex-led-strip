#!/usr/bin/env python3
"""Install Codex LED status lights for an ELK-BLEDOB / LotusLamp BLE strip."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path


UUID_RE = re.compile(r"\b[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\b")
SKILL_DIR = Path(__file__).resolve().parents[1]
RUNTIME_SRC = SKILL_DIR / "scripts" / "runtime"
DEFAULT_INSTALL_DIR = Path.home() / ".codex" / "codexled"
DEFAULT_ENV_FILE = Path.home() / ".codex" / "led.env"
DEFAULT_NAME = "ELK-BLEDOB"


def run(command: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, check=check, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def copy_runtime(install_dir: Path) -> None:
    install_dir.mkdir(parents=True, exist_ok=True)
    for item in RUNTIME_SRC.iterdir():
        target = install_dir / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)
    for script in (
        "led-working",
        "led-done",
        "install-codex-led-daemon",
        "install-codex-led-watcher",
        "uninstall-codex-led-daemon",
        "uninstall-codex-led-watcher",
    ):
        path = install_dir / script
        if path.exists():
            path.chmod(path.stat().st_mode | 0o111)


def ensure_venv(install_dir: Path) -> None:
    python = install_dir / ".venv" / "bin" / "python"
    if not python.exists():
        run([sys.executable, "-m", "venv", str(install_dir / ".venv")])
    run([str(python), "-m", "pip", "install", "-r", str(install_dir / "requirements.txt")])


def build_ble_scan_app(install_dir: Path) -> Path:
    app = install_dir / "BleScan.app"
    macos = app / "Contents" / "MacOS"
    macos.mkdir(parents=True, exist_ok=True)
    plist = app / "Contents" / "Info.plist"
    plist.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key>
  <string>BleScan</string>
  <key>CFBundleIdentifier</key>
  <string>local.codexled.blescan</string>
  <key>CFBundleName</key>
  <string>BleScan</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>NSBluetoothAlwaysUsageDescription</key>
  <string>BleScan needs Bluetooth access to find your ELK-BLEDOB LED strip.</string>
  <key>NSBluetoothPeripheralUsageDescription</key>
  <string>BleScan needs Bluetooth access to find your ELK-BLEDOB LED strip.</string>
</dict>
</plist>
""",
        encoding="utf-8",
    )
    run(
        [
            "swiftc",
            str(install_dir / "tools" / "BleScan.swift"),
            "-framework",
            "CoreBluetooth",
            "-framework",
            "Foundation",
            "-o",
            str(macos / "BleScan"),
        ]
    )
    run(["codesign", "--force", "--deep", "--sign", "-", str(app)])
    return app


def scan_address(install_dir: Path, name: str, timeout: int) -> str:
    app = build_ble_scan_app(install_dir)
    log_file = Path("/tmp/codexled-ble-scan.log")
    log_file.unlink(missing_ok=True)
    print(f"正在扫描蓝牙灯带：名称包含 {name!r}，超时 {timeout} 秒。首次运行请允许 BleScan 使用蓝牙。")
    run(["open", "-W", "-n", "-a", str(app), "--args", "--name", name, "--timeout", str(timeout), "--log", str(log_file)])
    output = log_file.read_text(encoding="utf-8") if log_file.exists() else ""
    match = UUID_RE.search(output)
    if not match:
        raise RuntimeError(
            "没有扫描到灯带 UUID。请确认灯带通电、手机宝莲灯 Pro 已断开连接，并在系统设置里允许 BleScan 蓝牙权限。\n"
            f"扫描输出：\n{output}"
        )
    return match.group(0).upper()


def read_existing_address(env_file: Path) -> str | None:
    if not env_file.is_file():
        return None
    match = UUID_RE.search(env_file.read_text(encoding="utf-8"))
    if not match:
        return None
    return match.group(0).upper()


def stop_existing_services() -> None:
    for label in ("local.codexled.watcher", "local.codexled.daemon"):
        run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"], check=False)
    time.sleep(1)


def write_env(env_file: Path, address: str, name: str, rainbow_mode: str) -> None:
    env_file.parent.mkdir(parents=True, exist_ok=True)
    env_file.write_text(
        f"""# Codex LED 灯带配置，由 codex-led-strip skill 自动生成。
export CODEX_LED_ADDRESS="{address}"
export CODEX_LED_NAME="{name}"
export CODEX_LED_RAINBOW_MODE="{rainbow_mode}"
""",
        encoding="utf-8",
    )


def install_launchd(install_dir: Path) -> None:
    run([str(install_dir / "install-codex-led-daemon")], cwd=install_dir)
    run([str(install_dir / "install-codex-led-watcher")], cwd=install_dir)


def request_state(state: str) -> None:
    request_file = Path.home() / ".codex" / "led-request"
    request_file.parent.mkdir(parents=True, exist_ok=True)
    request_file.write_text(f"{state}\n", encoding="utf-8")


def configure_notify_hook(install_dir: Path) -> None:
    hook = Path.home() / ".codex" / "bin" / "codex-turn-ended-notify.sh"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(
        f"""#!/bin/zsh
set -u

LOG_FILE="$HOME/.codex/notify-sound.log"
{{
    print "[$(/bin/date '+%Y-%m-%d %H:%M:%S')] Codex 完成通知触发"
}} >> "$LOG_FILE"

(
    print "done" > "$HOME/.codex/led-request"
    print "[$(/bin/date '+%Y-%m-%d %H:%M:%S')] LED 完成请求已写入" >> "$LOG_FILE"

    /usr/bin/osascript -e 'display notification "任务已完成" with title "Codex" sound name "Glass"' >/dev/null 2>&1
    print "[$(/bin/date '+%Y-%m-%d %H:%M:%S')] 通知中心声音已触发：Glass" >> "$LOG_FILE"

    SOUND_FILE="/System/Library/Sounds/Glass.aiff"
    if [[ -r "$SOUND_FILE" ]]; then
        /usr/bin/afplay -v 1 "$SOUND_FILE" >/dev/null 2>&1
        print "[$(/bin/date '+%Y-%m-%d %H:%M:%S')] 系统声音播放完成：$SOUND_FILE" >> "$LOG_FILE"
    fi
) </dev/null &!

exit 0
""",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    print(f"已写入完成通知脚本：{hook}")
    configure_codex_notify(hook)


def toml_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def configure_codex_notify(hook: Path) -> None:
    config = Path.home() / ".codex" / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    text = config.read_text(encoding="utf-8") if config.exists() else ""

    sky = (
        Path.home()
        / ".codex"
        / "computer-use"
        / "Codex Computer Use.app"
        / "Contents"
        / "SharedSupport"
        / "SkyComputerUseClient.app"
        / "Contents"
        / "MacOS"
        / "SkyComputerUseClient"
    )
    hook_json = f'["{str(hook).replace("/", "\\/")}"]'
    if sky.exists():
        notify_line = (
            "notify = ["
            f"{toml_string(str(sky))}, "
            '"turn-ended", '
            '"--previous-notify", '
            f"{toml_string(hook_json)}"
            "]"
        )
    else:
        notify_line = f"notify = [{toml_string(str(hook))}]"

    lines = text.splitlines()
    replaced = False
    for index, line in enumerate(lines):
        if line.strip().startswith("notify ="):
            lines[index] = notify_line
            replaced = True
            break
    if not replaced:
        insert_at = 0
        while insert_at < len(lines) and lines[insert_at].strip() and not lines[insert_at].startswith("["):
            insert_at += 1
        lines.insert(insert_at, notify_line)
    config.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"已更新 Codex notify 配置：{config}")


def main() -> int:
    parser = argparse.ArgumentParser(description="自动安装 Codex LED 灯带状态指示。")
    parser.add_argument("--install-dir", type=Path, default=DEFAULT_INSTALL_DIR)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--name", default=DEFAULT_NAME)
    parser.add_argument("--address", help="已知 CoreBluetooth UUID；提供后跳过扫描。")
    parser.add_argument("--rainbow-mode", default="0x87")
    parser.add_argument("--scan-timeout", type=int, default=10)
    parser.add_argument("--skip-test", action="store_true", help="跳过 working/done 冒烟测试。")
    parser.add_argument("--no-notify-hook", action="store_true", help="不写入 Codex 完成通知脚本。")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.dry_run:
        print(f"将安装到：{args.install_dir}")
        print(f"将写入配置：{args.env_file}")
        print(f"将扫描名称：{args.name}")
        return 0

    copy_runtime(args.install_dir)
    ensure_venv(args.install_dir)
    if args.address:
        address = args.address.upper()
    else:
        stop_existing_services()
        try:
            address = scan_address(args.install_dir, args.name, args.scan_timeout)
            print(f"扫描到灯带 UUID：{address}")
        except RuntimeError as exc:
            existing = read_existing_address(args.env_file)
            if not existing:
                raise SystemExit(str(exc)) from exc
            address = existing
            print(str(exc))
            print(f"未扫描到新广播，沿用已有 UUID：{address}")
    write_env(args.env_file, address, args.name, args.rainbow_mode)
    install_launchd(args.install_dir)
    if not args.no_notify_hook:
        configure_notify_hook(args.install_dir)

    print(f"已写入灯带 UUID：{address}")
    print(f"配置文件：{args.env_file}")
    print(f"运行目录：{args.install_dir}")

    if not args.skip_test:
        print("正在测试：working -> done")
        request_state("working")
        time.sleep(1)
        request_state("done")
        time.sleep(1)
        print("测试请求已发送。查看日志：tail -f ~/.codex/led-daemon.log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
