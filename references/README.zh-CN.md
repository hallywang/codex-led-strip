# Codex 蓝牙 LED 灯带状态灯

这个 skill 用 `ELK-BLEDOB` / LotusLamp / 宝莲灯 Pro 类蓝牙灯带显示 Codex 状态：

- Codex 开始工作：灯带进入七色渐变/闪烁效果。
- Codex 完成工作：灯带变成绿色常亮，并保留完成提示音。

## 一句话安装

在 skill 目录运行：

```bash
python3 scripts/setup_codex_led.py
```

脚本会自动完成：

1. 安装运行时到 `~/.codex/codexled`
2. 创建 Python 虚拟环境并安装蓝牙依赖
3. 编译 macOS 原生蓝牙扫描工具 `BleScan.app`
4. 自动扫描名称包含 `ELK-BLEDOB` 的灯带
5. 把扫描到的 UUID 写入 `~/.codex/led.env`
6. 安装常驻 LED daemon，保持蓝牙连接以提升切换速度
7. 安装 Codex watcher，检测 Codex 开始运行
8. 配置 Codex 完成通知，结束时切回绿色并播放声音
9. 自动发送一次 `working -> done` 测试

首次扫描时 macOS 会提示 `BleScan.app` 请求蓝牙权限，请点“允许”。

## 已知 UUID 时跳过扫描

```bash
python3 scripts/setup_codex_led.py --address 6F9FF886-D205-7B66-E4C9-3450999B81E1
```

## 常用检查命令

查看灯带配置：

```bash
cat ~/.codex/led.env
```

手动切换状态：

```bash
~/.codex/codexled/led-working
~/.codex/codexled/led-done
```

查看日志：

```bash
tail -f ~/.codex/led-daemon.log
tail -f ~/.codex/led-watcher.log
tail -f ~/.codex/notify-sound.log
```

查看服务是否运行：

```bash
launchctl print "gui/$(id -u)/local.codexled.daemon" | grep 'state ='
launchctl print "gui/$(id -u)/local.codexled.watcher" | grep 'state ='
```

## 工作原理

`led-working` 和 `led-done` 不直接连接蓝牙，只写入 `~/.codex/led-request`，所以会立刻返回。

真正的蓝牙操作由 `local.codexled.daemon` 常驻进程执行。daemon 会提前连接灯带，之后状态切换通常是毫秒级。

`local.codexled.watcher` 监听 Codex 本地日志，发现新的用户 turn 后写入 `working` 请求。Codex 的 `turn-ended` notify 脚本在完成时写入 `done` 请求。

## 常见问题

### 扫描不到灯带

- 确认灯带通电。
- 确认手机上的宝莲灯 Pro 已断开，灯带通常只能同时连接一个 BLE 客户端。
- 到系统设置的“隐私与安全性 -> 蓝牙”里允许 `BleScan.app`。
- 重新运行 `python3 scripts/setup_codex_led.py`。

### 手动命令返回很快，但灯不变

看 daemon 日志：

```bash
tail -50 ~/.codex/led-daemon.log
```

如果看到连接错误，重新断开手机 app 或重启灯带。

### Codex 完成后没变绿或没声音

看完成通知日志：

```bash
tail -50 ~/.codex/notify-sound.log
```

确认 `~/.codex/config.toml` 里有 `notify = ...` 配置。

### 卸载

```bash
~/.codex/codexled/uninstall-codex-led-watcher
~/.codex/codexled/uninstall-codex-led-daemon
```

如果不再需要配置文件：

```bash
rm -f ~/.codex/led.env ~/.codex/led-request
rm -rf ~/.codex/codexled
```
