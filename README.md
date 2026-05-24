# Codex LED Strip

用 ELK-BLEDOB / LotusLamp / 宝莲灯 Pro 类蓝牙 BLE 灯带显示 Codex Desktop 的工作状态。

- Codex 开始处理任务时：灯带进入七色渐变/闪烁效果。
- Codex 完成任务时：灯带切到配置好的完成状态。
- 状态切换走常驻 BLE daemon，避免每次命令都重新连接蓝牙导致的 10 秒级延迟。

## 适用场景

这个仓库是一个 Codex skill。适合希望把蓝牙灯带当作 Codex 工作状态灯的人，尤其是使用 `ELK-BLEDOB`、LotusLamp 或宝莲灯 Pro App 能控制的 BLE 灯带。

当前实现主要面向 macOS，因为它依赖 CoreBluetooth 扫描工具、`launchctl` 和 Codex Desktop 的本地 notify 配置。

## 目录结构

```text
.
├── SKILL.md                         # Codex 读取的 skill 入口
├── agents/openai.yaml               # Codex UI 元数据
└── scripts/
    ├── setup_codex_led.py            # 一键安装脚本
    └── runtime/                      # 安装到 ~/.codex/codexled 的运行时
```

## 安装为 Codex Skill

把本仓库放到 Codex skills 目录下：

```bash
mkdir -p ~/.codex/skills
cp -R /path/to/codex-led-strip ~/.codex/skills/codex-led-strip
```

之后在 Codex 里可以直接说类似：

```text
使用 codex-led-strip，帮我配置 ELK-BLEDOB 灯带作为 Codex 状态灯
```

也可以手动进入 skill 目录运行安装脚本：

```bash
cd ~/.codex/skills/codex-led-strip
python3 scripts/setup_codex_led.py
```

## 一键安装会做什么

`scripts/setup_codex_led.py` 会自动执行：

1. 复制运行时到 `~/.codex/codexled`
2. 创建 Python 虚拟环境并安装 `bleak`
3. 编译 macOS 原生蓝牙扫描工具 `BleScan.app`
4. 扫描名称包含 `ELK-BLEDOB` 的灯带
5. 写入 `~/.codex/codexled/led.env`
6. 安装常驻 BLE daemon：`local.codexled.daemon`
7. 安装 Codex watcher：`local.codexled.watcher`
8. 配置 Codex turn-ended notify，让任务结束时写入 `done` LED 请求，并保留安装前已有的 notify 命令
9. 发送一次 `working -> done` 冒烟测试

首次扫描时，macOS 可能会弹出蓝牙权限提示，请允许 `BleScan.app` 使用蓝牙。

## 已知 UUID 时跳过扫描

如果已经知道 macOS CoreBluetooth UUID，可以直接传入：

```bash
python3 scripts/setup_codex_led.py --address XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX
```

常用参数：

```bash
python3 scripts/setup_codex_led.py \
  --name ELK-BLEDOB \
  --working-state effect:gradient_rgbycmw \
  --done-state color:green \
  --scan-timeout 10
```

兼容旧参数：

```bash
python3 scripts/setup_codex_led.py --rainbow-mode 0x8a
```

## 自定义 working / done 灯效

安装脚本会把状态写进 `~/.codex/codexled/led.env`：

```bash
export CODEX_LED_WORKING_STATE="effect:gradient_rgbycmw"
export CODEX_LED_DONE_STATE="color:green"
```

两者都可以设成颜色、内置灯效、开灯或关灯：

```bash
export CODEX_LED_WORKING_STATE="effect:blink_rgbycmw"
export CODEX_LED_DONE_STATE="effect:gradient_g"
```

如果 working 和 done 配置成相同效果，安装脚本和 daemon 日志会提醒，因为任务开始和结束时灯带不会有明显变化。

## 支持的颜色

颜色写法支持名称、十六进制和 RGB 三元组：

```bash
color:green
color:#00ff00
color:0,255,0
```

内置颜色名称：

| 名称 | RGB |
| --- | --- |
| `red` | `255,0,0` |
| `green` | `0,255,0` |
| `blue` | `0,0,255` |
| `yellow` | `255,255,0` |
| `cyan` | `0,255,255` |
| `magenta` | `255,0,255` |
| `white` | `255,255,255` |
| `warm_white` | `255,180,80` |
| `orange` | `255,128,0` |
| `purple` | `128,0,255` |
| `pink` | `255,64,160` |

## 支持的内置灯效

灯效写法支持名称或十六进制编号：

```bash
effect:gradient_rgbycmw
effect:0x8a
```

内置灯效编号参考 ELK-BLEDOM / Lotus Lantern 社区逆向资料；不同批次控制器可能存在差异。可参考 arduino12 的 [ble_rgb_led_strip_controller](https://github.com/arduino12/ble_rgb_led_strip_controller) 和 8none1 的 [elk-bledob](https://github.com/8none1/elk-bledob)。

| 编号 | 名称 | 说明 |
| --- | --- | --- |
| `0x87` | `jump_rgb` | RGB 跳变 |
| `0x88` | `jump_rgbycmw` | 红绿蓝黄青紫白跳变 |
| `0x89` | `gradient_rgb` | RGB 渐变 |
| `0x8a` | `gradient_rgbycmw` | 红绿蓝黄青紫白渐变 |
| `0x8b` | `gradient_r` | 红色渐变 |
| `0x8c` | `gradient_g` | 绿色渐变 |
| `0x8d` | `gradient_b` | 蓝色渐变 |
| `0x8e` | `gradient_y` | 黄色渐变 |
| `0x8f` | `gradient_c` | 青色渐变 |
| `0x90` | `gradient_m` | 紫色渐变 |
| `0x91` | `gradient_w` | 白色渐变 |
| `0x92` | `gradient_rg` | 红绿渐变 |
| `0x93` | `gradient_rb` | 红蓝渐变 |
| `0x94` | `gradient_gb` | 绿蓝渐变 |
| `0x95` | `blink_rgbycmw` | 红绿蓝黄青紫白闪烁 |
| `0x96` | `blink_r` | 红色闪烁 |
| `0x97` | `blink_g` | 绿色闪烁 |
| `0x98` | `blink_b` | 蓝色闪烁 |
| `0x99` | `blink_y` | 黄色闪烁 |
| `0x9a` | `blink_c` | 青色闪烁 |
| `0x9b` | `blink_m` | 紫色闪烁 |
| `0x9c` | `blink_w` | 白色闪烁 |

## 使用和检查

查看当前灯带配置：

```bash
cat ~/.codex/codexled/led.env
```

手动切换状态：

```bash
~/.codex/codexled/led-working
~/.codex/codexled/led-done
```

查看日志：

```bash
tail -f ~/.codex/codexled/logs/led-daemon.log
tail -f ~/.codex/codexled/logs/led-watcher.log
tail -f ~/.codex/codexled/logs/led-notify.log
```

检查 launchd 服务：

```bash
launchctl print "gui/$(id -u)/local.codexled.daemon" | grep 'state ='
launchctl print "gui/$(id -u)/local.codexled.watcher" | grep 'state ='
```

## 测试颜色和灯效枚举

仓库提供一个独立测试脚本，用来校验枚举解析和人工观察灯带实际效果。

只校验并打印命令字节，不连接灯带：

```bash
python3 scripts/test_led_states.py
```

真实连接灯带，按顺序播放所有颜色和灯效：

```bash
python3 scripts/test_led_states.py --run
```

默认通过已安装的常驻 daemon 发送请求，避免测试脚本自己重复连接蓝牙。需要绕过 daemon 直接用 bleak 连接时再加 `--direct-ble`。

只测试灯效或颜色：

```bash
python3 scripts/test_led_states.py --run --only effects
python3 scripts/test_led_states.py --run --only colors
```

调整每个状态停留时间：

```bash
python3 scripts/test_led_states.py --run --pause 2
```

测试自定义状态：

```bash
python3 scripts/test_led_states.py --run --custom color:#00ff00 --custom effect:0x8a
```

默认读取 `~/.codex/codexled/led.env`。如果要测试另一条灯带，可以传 `--address`。

## 工作原理

`led-working` 和 `led-done` 不直接连接蓝牙，只写入 `~/.codex/codexled/led-request`，因此命令会立刻返回。

`local.codexled.daemon` 常驻运行并保持 BLE 连接，收到 `working` 请求后发送配置好的工作中命令，收到 `done` 请求后发送配置好的完成命令。

`local.codexled.watcher` 监听 Codex 本地日志，发现新的用户任务后写入 `working` 请求。Codex 的 turn-ended notify 脚本在任务完成时写入 `done` 请求。

安装脚本会读取安装前已有的 `~/.codex/config.toml` 里的完整 `notify` 配置，并把它作为 previous notify 继续调用；这个 skill 只负责在这条链路前面增加 LED hook，不应该吞掉或替换用户已有的 Codex 原生 notify、自定义声音脚本或其他通知命令。

如果安装后当前会话完成时没有切到 done 状态，但手动运行 `~/.codex/codexled/codex-led-done-hook.sh` 正常，通常是 Codex Desktop 还在使用启动时加载的旧 notify 配置。重启 Codex Desktop 或开启新会话后再测试。

## 故障排查

扫描不到灯带时：

- 确认灯带通电。
- 断开手机上的宝莲灯 Pro App，很多灯带一次只能连接一个 BLE 客户端。
- 到 macOS “系统设置 -> 隐私与安全性 -> 蓝牙”里允许 `BleScan.app`。
- 重新运行安装脚本。

手动命令返回很快但灯不变时：

```bash
tail -50 ~/.codex/codexled/logs/led-daemon.log
```

Codex 完成后灯带没切换时：

```bash
tail -50 ~/.codex/codexled/logs/led-notify.log
```

同时确认 `~/.codex/config.toml` 里存在 `notify = ...` 配置。如果你原本有自定义 notify，安装后应该被作为 previous notify 保留。

## 卸载

```bash
~/.codex/codexled/uninstall-codex-led-watcher
~/.codex/codexled/uninstall-codex-led-daemon
rm -rf ~/.codex/codexled
```

如果也要删除 skill：

```bash
rm -rf ~/.codex/skills/codex-led-strip
```

## 安全和隐私

本项目只在本机读写 Codex 配置、launchd 用户服务、蓝牙灯带配置和本地日志。灯带 UUID 会写入 `~/.codex/codexled/led.env`，不建议提交到公开仓库。安装后的运行状态、请求文件和日志都保存在 `~/.codex/codexled/` 下，避免污染 `~/.codex` 根目录。

## 许可证

MIT License。详见 [LICENSE](LICENSE)。
