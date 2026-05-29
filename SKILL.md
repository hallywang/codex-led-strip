---
name: codex-led-strip
description: Use when a user wants Codex Desktop status lights with an ELK-BLEDOB, LotusLamp, 宝莲灯 Pro, or similar Bluetooth BLE LED strip; when they ask to scan a light strip address, configure led.env, install Codex running/finished hooks, make Codex flash while working, or turn solid green when done.
---

# Codex LED Strip

## Goal

Set up a BLE LED strip as a Codex status light:

- `UserPromptSubmit`: LED enters the configured thinking color/effect.
- `PreToolUse`: LED enters the configured working color/effect.
- `PermissionRequest`: LED enters the configured waiting color/effect.
- `Stop`: LED changes to the configured done color/effect.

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
5. Write `~/.codex/codexled/led.env` with `CODEX_LED_ADDRESS`.
6. Install launchd services:
   - `local.codexled.daemon`: keeps BLE warm and consumes `~/.codex/codexled/led-request`
7. Write `~/.codex/hooks.json` so `UserPromptSubmit`, `PreToolUse`, `PermissionRequest`, and `Stop` send LED state requests through Codex lifecycle hooks.
8. Back up `~/.codex/config.toml`; if old LED notify wrapping is present, remove only that wrapper and preserve the user's original notify command.
9. Send a quick `working -> done` smoke test.

After installation, tell the user that Codex may ask them to review/trust the new hooks. The user must approve/trust the hooks inside Codex before real turns can trigger the LED. If the current Codex session started before installation, restarting Codex Desktop or opening a new session is usually required.

If the user already knows the CoreBluetooth UUID, skip scanning:

```bash
python3 scripts/setup_codex_led.py --address XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX
```

Use a different device name or state effects:

```bash
python3 scripts/setup_codex_led.py --name ELK-BLEDOB --thinking-state effect:gradient_rgbycmw --working-state effect:blink_rgbycmw --waiting-state effect:blink_y --done-state color:green --active-timeout 30
```

Supported state values include `color:green`, `color:#00ff00`, `color:0,255,0`, `effect:gradient_rgbycmw`, `effect:0x8a`, `on`, and `off`. The root `README.md` contains the full color and effect list.

`--active-timeout` is a fallback for manual stop/cancel. Codex hooks do not currently expose a dedicated user-cancel event, so the daemon automatically switches active states (`thinking`, `working`, `waiting`) back to done when no later hook arrives before this timeout. `0` disables this fallback.

## After Setup

Show the user the important files and commands:

```bash
cat ~/.codex/codexled/led.env
~/.codex/codexled/led-working
~/.codex/codexled/led-done
python3 scripts/test_led_states.py
python3 scripts/test_led_states.py --run --only effects
tail -f ~/.codex/codexled/logs/led-daemon.log
tail -f ~/.codex/codexled/logs/led-hook.log
```

Expected behavior:

- `led-working` returns immediately; daemon log should show `working ok`.
- `led-done` returns immediately; daemon log should show `done ok`.
- `UserPromptSubmit` should trigger `thinking`.
- `PreToolUse` should trigger `working`.
- `PermissionRequest` should trigger `waiting`.
- `Stop` should trigger `done`.
- Manual stop/cancel may not trigger `Stop`; the active timeout should eventually switch the LED back to done.
- If manual scripts work but hooks do not, tell the user to review/trust hooks in Codex and restart Codex Desktop or start a new session.

## Troubleshooting

- If scan finds nothing, tell the user to power on the strip, disconnect 宝莲灯 Pro on the phone, and allow `BleScan.app` in macOS Bluetooth privacy settings.
- If scripts return quickly but the light does not change, inspect `~/.codex/codexled/logs/led-daemon.log`.
- If Codex hooks do not change the light, inspect `~/.codex/codexled/logs/led-hook.log` and verify `~/.codex/hooks.json` is trusted by Codex.
- If BLE changes become slow, verify `local.codexled.daemon` is running:

```bash
launchctl print "gui/$(id -u)/local.codexled.daemon" | grep 'state ='
```
