---
name: codex-led-strip
description: Use when a user wants Codex Desktop status lights with an ELK-BLEDOB, LotusLamp, 宝莲灯 Pro, or similar Bluetooth BLE LED strip; when they ask to scan a light strip address, configure led.env, install Codex running/finished hooks, make Codex flash while working, or turn solid green when done.
---

# Codex LED Strip

## Goal

Set up a BLE LED strip as a Codex status light:

- Codex starts a turn: LED enters the configured running effect.
- Codex finishes a turn: LED changes to solid green and the normal completion sound plays.

Prefer the bundled setup script. It installs a persistent BLE daemon so state changes are fast; `led-working` and `led-done` only write a request file.

## One-Step Setup

Run this from the skill directory:

```bash
python3 scripts/setup_codex_led.py
```

The script will:

1. Copy runtime files to `~/.codex/codexled`.
2. Create a virtualenv and install `bleak`.
3. Compile a small native macOS `BleScan.app`.
4. Scan for a device whose name contains `ELK-BLEDOB`.
5. Write `~/.codex/led.env` with `CODEX_LED_ADDRESS`.
6. Install launchd services:
   - `local.codexled.daemon`: keeps BLE warm and consumes `~/.codex/led-request`
   - `local.codexled.watcher`: detects new Codex turns and sends `working`
7. Configure `~/.codex/bin/codex-turn-ended-notify.sh` and `~/.codex/config.toml` so turn-ended sends `done`.
8. Send a quick `working -> done` smoke test.

If the user already knows the CoreBluetooth UUID, skip scanning:

```bash
python3 scripts/setup_codex_led.py --address XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX
```

Use a different device name or effect mode:

```bash
python3 scripts/setup_codex_led.py --name ELK-BLEDOB --rainbow-mode 0x87
```

## After Setup

Show the user the important files and commands:

```bash
cat ~/.codex/led.env
~/.codex/codexled/led-working
~/.codex/codexled/led-done
tail -f ~/.codex/led-daemon.log
tail -f ~/.codex/led-watcher.log
```

Expected behavior:

- `led-working` returns immediately; daemon log should show `working ok`.
- `led-done` returns immediately; daemon log should show `done ok`.
- A new Codex turn should trigger `led-working`.
- Turn completion should trigger `done` and play the completion sound.

## Troubleshooting

- If scan finds nothing, tell the user to power on the strip, disconnect 宝莲灯 Pro on the phone, and allow `BleScan.app` in macOS Bluetooth privacy settings.
- If scripts return quickly but the light does not change, inspect `~/.codex/led-daemon.log`.
- If Codex completion does not change the light or play sound, inspect `~/.codex/notify-sound.log` and verify `~/.codex/config.toml` has a `notify = ...` line.
- If BLE changes become slow, verify `local.codexled.daemon` is running:

```bash
launchctl print "gui/$(id -u)/local.codexled.daemon" | grep 'state ='
```

## Chinese User Guide

For user-facing Chinese instructions, read `references/README.zh-CN.md` before explaining setup or handoff.
