#!/usr/bin/env python3
"""Install Codex LED status lights for an ELK-BLEDOB / LotusLamp BLE strip."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path


UUID_RE = re.compile(r"\b[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\b")
SKILL_DIR = Path(__file__).resolve().parents[1]
RUNTIME_SRC = SKILL_DIR / "scripts" / "runtime"
DEFAULT_INSTALL_DIR = Path.home() / ".codex" / "codexled"
DEFAULT_ENV_FILE = DEFAULT_INSTALL_DIR / "led.env"
LEGACY_ENV_FILE = Path.home() / ".codex" / "led.env"
DEFAULT_NAME = "ELK-BLEDOB"
DEFAULT_THINKING_STATE = "effect:gradient_rgbycmw"
DEFAULT_WORKING_STATE = "effect:gradient_rgbycmw"
DEFAULT_WAITING_STATE = "effect:blink_y"
DEFAULT_DONE_STATE = "color:green"
DEFAULT_ACTIVE_TIMEOUT_SECONDS = 30.0

sys.path.insert(0, str(RUNTIME_SRC))
from ledctl import normalize_action_spec  # noqa: E402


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
        "uninstall-codex-led-daemon",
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


def write_env(
    env_file: Path,
    address: str,
    name: str,
    thinking_state: str,
    working_state: str,
    waiting_state: str,
    done_state: str,
    active_timeout: float,
) -> None:
    env_file.parent.mkdir(parents=True, exist_ok=True)
    env_file.write_text(
        f"""# Codex LED 灯带配置，由 codex-led-strip skill 自动生成。
export CODEX_LED_ADDRESS="{address}"
export CODEX_LED_NAME="{name}"
export CODEX_LED_THINKING_STATE="{thinking_state}"
export CODEX_LED_WORKING_STATE="{working_state}"
export CODEX_LED_WAITING_STATE="{waiting_state}"
export CODEX_LED_DONE_STATE="{done_state}"
export CODEX_LED_ACTIVE_TIMEOUT_SECONDS="{active_timeout:g}"
""",
        encoding="utf-8",
    )


def validate_states(thinking_state: str, working_state: str, waiting_state: str, done_state: str) -> tuple[str, str, str, str]:
    try:
        thinking = normalize_action_spec(thinking_state)
        working = normalize_action_spec(working_state)
        waiting = normalize_action_spec(waiting_state)
        done = normalize_action_spec(done_state)
    except ValueError as exc:
        raise SystemExit(f"灯效配置无效：{exc}") from exc
    if working == done:
        print(f"提醒：working 和 done 的灯效配置相同，都是 {working}。这样任务开始/结束时灯带不会有明显变化。")
    return thinking, working, waiting, done


def install_launchd(install_dir: Path) -> None:
    run([str(install_dir / "install-codex-led-daemon")], cwd=install_dir)


def uninstall_legacy_watcher(install_dir: Path) -> None:
    plist = Path.home() / "Library" / "LaunchAgents" / "local.codexled.watcher.plist"
    run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], check=False)
    plist.unlink(missing_ok=True)


def remove_legacy_runtime_files(install_dir: Path) -> None:
    for filename in (
        "codex-led-done-hook.sh",
        "codex_led_notify.py",
        "codex_led_watcher.py",
        "install-codex-led-watcher",
        "uninstall-codex-led-watcher",
        "led-watcher-state.json",
        "logs/led-notify.log",
        "logs/led-watcher.log",
        "logs/led-watcher.stdout.log",
        "logs/led-watcher.stderr.log",
    ):
        (install_dir / filename).unlink(missing_ok=True)


def request_state(state: str, install_dir: Path) -> None:
    request_file = install_dir / "led-request"
    request_file.parent.mkdir(parents=True, exist_ok=True)
    request_file.write_text(f"{state}\n", encoding="utf-8")


def backup_config(config: Path) -> Path | None:
    if not config.exists():
        return None
    backup = config.with_name(f"{config.name}.codex-led-backup-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(config, backup)
    return backup


def toml_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def is_led_notify_hook(value: str) -> bool:
    if "codex_led_hook.py" in value or "codex-led-done-hook.sh" in value:
        return True
    path = Path(value)
    if not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return "led-request" in text and "Codex LED" in text


def previous_notify_index(parts: list[str]) -> int | None:
    for index, item in enumerate(parts):
        if item == "--previous-notify" and index + 1 < len(parts):
            return index
    return None


def parse_previous_notify(parts: list[str]) -> tuple[int, list[str]] | None:
    index = previous_notify_index(parts)
    if index is None:
        return None
    try:
        previous = json.loads(parts[index + 1])
    except json.JSONDecodeError:
        return None
    if isinstance(previous, list) and all(isinstance(part, str) for part in previous):
        return index, previous
    return None


def notify_base(parts: list[str]) -> list[str]:
    index = previous_notify_index(parts)
    if index is None:
        return parts
    return parts[:index]


def clean_notify_chain(parts: list[str]) -> tuple[list[str] | None, bool]:
    if not parts:
        return None, False

    previous = parse_previous_notify(parts)
    if is_led_notify_hook(parts[0]):
        if previous is None:
            return None, True
        cleaned_previous, _changed = clean_notify_chain(previous[1])
        return cleaned_previous, True

    changed = False
    cleaned = list(parts)
    if previous is not None:
        index, previous_parts = previous
        cleaned_previous, previous_changed = clean_notify_chain(previous_parts)
        if previous_changed:
            changed = True
            if not cleaned_previous:
                cleaned = cleaned[:index]
            elif notify_base(cleaned) == notify_base(cleaned_previous):
                return cleaned_previous, True
            else:
                cleaned[index + 1] = json.dumps(cleaned_previous, ensure_ascii=False)
    return cleaned, changed


def restore_notify_without_led(config: Path) -> bool:
    if not config.exists():
        return False
    text = config.read_text(encoding="utf-8")
    try:
        notify = tomllib.loads(text).get("notify")
    except tomllib.TOMLDecodeError:
        return False
    if not isinstance(notify, list) or not notify or not all(isinstance(item, str) for item in notify):
        return False

    restored, changed = clean_notify_chain(notify)
    if not changed or not restored:
        return False

    notify_line = "notify = [" + ", ".join(toml_string(part) for part in restored) + "]"
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip().startswith("notify ="):
            lines[index] = notify_line
            config.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
            return True
    return False


def led_hooks_config(command: str) -> dict:
    hook = {"type": "command", "command": command, "timeout": 5}
    return {
        "UserPromptSubmit": [{"hooks": [{**hook, "statusMessage": "LED thinking"}]}],
        "PreToolUse": [{"matcher": "*", "hooks": [{**hook, "statusMessage": "LED working"}]}],
        "PermissionRequest": [{"matcher": "*", "hooks": [{**hook, "statusMessage": "LED waiting"}]}],
        "Stop": [{"hooks": [{**hook, "statusMessage": "LED done"}]}],
    }


def install_hooks_json(install_dir: Path, hooks_file: Path) -> None:
    hook = install_dir / "codex_led_hook.py"
    python = install_dir / ".venv" / "bin" / "python"
    command = f"{python} {hook}"
    hooks_file.parent.mkdir(parents=True, exist_ok=True)
    if hooks_file.exists():
        try:
            data = json.loads(hooks_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{hooks_file} 不是合法 JSON，请先修复或移走：{exc}") from exc
    else:
        data = {}
    hooks = data.setdefault("hooks", {})
    led_events = led_hooks_config(command)
    for event_name, groups in led_events.items():
        existing_groups = hooks.get(event_name, [])
        if not isinstance(existing_groups, list):
            existing_groups = []
        filtered = []
        for group in existing_groups:
            handlers = group.get("hooks", []) if isinstance(group, dict) else []
            if not any(isinstance(handler, dict) and is_led_notify_hook(str(handler.get("command", ""))) for handler in handlers):
                filtered.append(group)
        hooks[event_name] = filtered + groups
    hooks_file.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"已写入 Codex hooks 配置：{hooks_file}")


def main() -> int:
    parser = argparse.ArgumentParser(description="自动安装 Codex LED 灯带状态指示。")
    parser.add_argument("--install-dir", type=Path, default=DEFAULT_INSTALL_DIR)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--name", default=DEFAULT_NAME)
    parser.add_argument("--address", help="已知 CoreBluetooth UUID；提供后跳过扫描。")
    parser.add_argument("--thinking-state", default=DEFAULT_THINKING_STATE, help="Codex 收到 prompt 后、调用工具前的灯效。")
    parser.add_argument("--working-state", default=DEFAULT_WORKING_STATE, help="Codex 工作中灯效，如 effect:gradient_rgbycmw、effect:0x8a、color:blue。")
    parser.add_argument("--waiting-state", default=DEFAULT_WAITING_STATE, help="Codex 等待权限确认时的灯效。")
    parser.add_argument("--done-state", default=DEFAULT_DONE_STATE, help="Codex 完成后灯效，如 color:green、effect:blink_g、off。")
    parser.add_argument("--active-timeout", type=float, default=DEFAULT_ACTIVE_TIMEOUT_SECONDS, help="thinking/working/waiting 无后续 hook 时自动切回 done 的秒数；0 表示禁用。")
    parser.add_argument("--rainbow-mode", help="兼容旧参数；等同于 --working-state effect:<mode>。")
    parser.add_argument("--scan-timeout", type=int, default=10)
    parser.add_argument("--hooks-file", type=Path, default=Path.home() / ".codex" / "hooks.json")
    parser.add_argument("--skip-test", action="store_true", help="跳过 working/done 冒烟测试。")
    parser.add_argument("--no-hooks", action="store_true", help="不写入 Codex hooks.json。")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    working_state = f"effect:{args.rainbow_mode}" if args.rainbow_mode else args.working_state
    thinking_state, working_state, waiting_state, done_state = validate_states(args.thinking_state, working_state, args.waiting_state, args.done_state)

    if args.dry_run:
        print(f"将安装到：{args.install_dir}")
        print(f"将写入配置：{args.env_file}")
        print(f"将写入 hooks：{args.hooks_file}")
        print(f"将扫描名称：{args.name}")
        print(f"思考中灯效：{thinking_state}")
        print(f"工作中灯效：{working_state}")
        print(f"等待确认灯效：{waiting_state}")
        print(f"完成后灯效：{done_state}")
        print(f"主动状态超时：{args.active_timeout:g} 秒")
        return 0

    config_backup = backup_config(Path.home() / ".codex" / "config.toml")
    if config_backup:
        print(f"已备份 config.toml：{config_backup}")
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
                existing = read_existing_address(LEGACY_ENV_FILE)
            if not existing:
                raise SystemExit(str(exc)) from exc
            address = existing
            print(str(exc))
            print(f"未扫描到新广播，沿用已有 UUID：{address}")
    write_env(args.env_file, address, args.name, thinking_state, working_state, waiting_state, done_state, args.active_timeout)
    uninstall_legacy_watcher(args.install_dir)
    remove_legacy_runtime_files(args.install_dir)
    install_launchd(args.install_dir)
    if restore_notify_without_led(Path.home() / ".codex" / "config.toml"):
        print("已从 config.toml 移除旧 LED notify 包装，保留原有 notify 链。")
    if not args.no_hooks:
        install_hooks_json(args.install_dir, args.hooks_file)

    print(f"已写入灯带 UUID：{address}")
    print(f"思考中灯效：{thinking_state}")
    print(f"工作中灯效：{working_state}")
    print(f"等待确认灯效：{waiting_state}")
    print(f"完成后灯效：{done_state}")
    print(f"主动状态超时：{args.active_timeout:g} 秒")
    print(f"配置文件：{args.env_file}")
    print(f"运行目录：{args.install_dir}")
    print("提示：Codex hooks 需要在 Codex 中 review/trust；当前会话可能需要重启或开启新会话后生效。")

    if not args.skip_test:
        print("正在测试：working -> done")
        request_state("working", args.install_dir)
        time.sleep(1)
        request_state("done", args.install_dir)
        time.sleep(1)
        print(f"测试请求已发送。查看日志：tail -f {args.install_dir / 'logs' / 'led-daemon.log'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
