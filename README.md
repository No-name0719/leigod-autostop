# 雷神自动停加速（LeigodAutoStop）

雷神加速器（LeiGod）的加速会话不会被「退出界面」真正结束，导致人已经离开、时长还在扣。
这个小工具常驻托盘，周期性读取客户端日志和后台引擎状态，在**长时间无操作、客户端异常退出、关机、定时点**到达时自动把加速停掉。

> 非官方工具，不修改雷神客户端文件、不保存账号密码，普通权限运行。仅在 Windows 10/11 + 雷神 11.3.x 实测通过。

![主界面](docs/ui-preview.png)

## 功能

| 功能 | 行为 |
| --- | --- |
| 周期监控 | 每 2 秒读取 `main-*.log`、探测客户端/引擎进程、空闲时长 |
| 空闲提醒 | 连续 15 分钟（可配）无键鼠操作时弹托盘提醒 |
| 空闲自动停止 | 提醒后再等 5 分钟仍无人，自动停止加速 |
| 异常退出兜底 | 日志最后状态是「加速中」但 8 分钟没有新日志，判定客户端可能已退出并仍在计费，无人使用时立即停止 |
| 是否真在玩 | 前台全屏窗口 / 配置的游戏进程 + 低空闲，三者结合判断，避免误停正在游戏的人 |
| Steam 免费加速 | 识别 `isFreeTime` / `game_id=109`，仅 Steam 商店/社区加速时默认不打断 |
| 关机自动停止 | 拦截 `WM_QUERYENDSESSION`，先停加速再放行关机/重启 |
| 每日定时停止 | 可配置多个时间点（如 `03:00`），只对正在计费的加速生效 |
| 托盘常驻 | 关闭窗口不退出，托盘菜单可暂停监控、立即停止、退出 |
| 开机自启 | 可选写入当前用户 Run 键，带 `--minimized` 静默启动 |

## 快速开始

### 方式一：直接运行 exe

```text
dist\LeigodAutoStop.exe
```

首次启动会自动探测雷神安装目录与日志目录；没找到就在「设置 → 雷神路径」里手动选。

### 方式二：源码运行

```powershell
python -m pip install -r requirements.txt
python -m leigod_autostop
```

要求 Python 3.9+（开发环境 3.13），Windows 10/11。

## 它是怎么判断的

1. **加速状态**：解析 `resources\llogs\main-<日期>.log` 中的
   `notify [accelerating-status-change]` 事件（`running` / `normal`）。
   客户端只在开始/停止时写这个事件，另外每 5 分钟写一次 api 心跳；
   所以「最后状态 running + 日志很久没更新」= 客户端可能已经不在了。
2. **停止加速**：连接本地引擎 `ws://127.0.0.1:10908`，发送
   `{"method":100007,"param":{"game_id":-1,...}}`，等价于界面上的「停止加速」。
   实测该指令不需要登录态，界面退出后依然可用。
3. **是否在玩**：空闲时长 + 前台窗口是否全屏 + 用户配置的游戏进程名单。
   空闲超过 5 分钟时，即使游戏进程还在也不再视为「正在玩」。
4. **是否计费**：客户端日志里的 `isFreeTime` 字段；`game_id=109`（Steam 商店/社区）恒为免费。

更细的逆向记录见 [docs/research.md](docs/research.md)，架构见 [docs/design.md](docs/design.md)。

## 设置项

配置保存在 `%APPDATA%\LeigodAutoStop\config.json`，界面里都能改：

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `idle_remind_minutes` | 15 | 无操作多久后提醒 |
| `repeat_remind_minutes` | 10 | 提醒重复间隔 |
| `auto_stop_enabled` | true | 空闲后自动停止 |
| `auto_stop_grace_minutes` | 5 | 提醒后额外等待多久再停 |
| `stale_minutes` | 8 | 日志停滞判定阈值 |
| `skip_free` | true | 跳过 Steam 免费加速 |
| `stop_on_shutdown` | true | 关机/重启前停止 |
| `schedule_enabled` / `schedule_times` | false / `["03:00"]` | 每日定时停止 |
| `game_processes` | `[]` | 额外游戏进程名（子串匹配，如 `GTA5.exe`） |
| `start_with_windows` | false | 开机自启 |
| `minimize_to_tray` | true | 关闭窗口最小化到托盘 |
| `engine_port` | 10908 | 本地引擎端口 |
| `leigod_dir` / `log_dir` | 空 | 手动指定安装目录/日志目录 |

## 命令行

```text
python -m leigod_autostop                启动窗口
python -m leigod_autostop --minimized    最小化到托盘
python -m leigod_autostop --stop-now     只停止一次加速（适合给计划任务调用）
python -m leigod_autostop --diagnose     打印安装目录、日志、进程、引擎连通性
```

`--diagnose` 输出示例：

```json
{
  "install_dir": "D:\\games\\helper\\LeiGod_Acc",
  "log_dir": "D:\\games\\helper\\LeiGod_Acc\\resources\\llogs",
  "last_event": {"status": "running", "game_id": 8712, "is_free": false},
  "client_running": true,
  "engine_running": true,
  "engine_reachable": true,
  "idle_seconds": 123.4
}
```

### 用 Windows 计划任务兜底定时停止

即使没开 GUI 也能按时停：

```powershell
schtasks /Create /TN "LeigodAutoStop-Daily" /TR "\"D:\path\LeigodAutoStop.exe\" --stop-now" /SC DAILY /ST 03:00 /F
```

## 构建

```powershell
python -m pip install -r requirements.txt pyinstaller
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
# 产物：dist\LeigodAutoStop.exe
```

## 测试

```powershell
python -m pytest -q                 # 单元测试
python scripts/e2e_selftest.py      # 合成日志 + 真实引擎的端到端自检
```

## 常见问题

**关掉雷神界面后它还在计时吗？**
是。加速会话由后台引擎维持，本文档开头的场景就是这么来的。本工具在检测到「日志停滞 + 无人使用」时会通过引擎停掉。

**会误停我正在玩的游戏吗？**
正在全屏游戏或配置了游戏进程、且 5 分钟内有输入时不会停；只有空闲达到阈值才处理。

**只加速 Steam 商店/社区会扣时长吗？**
不会。客户端把这类加速标记为 `isFreeTime=true`，本工具默认跳过；但在 Steam 里启动的具体游戏仍按付费游戏计费。

**关机时一定能停吗？**
程序拦截关机消息后同步停止，通常 <1 秒；极端情况下（引擎先被系统结束）只能在下次启动时提示，无法本地停止。

**需要管理员权限吗？**
不需要。雷神以管理员运行，但本地引擎端口对普通进程开放，实测可以下发停止指令。

**客户端升级后失效怎么办？**
先跑 `--diagnose` 看日志目录/端口是否变化；日志格式或协议改动需要更新解析（见 `docs/research.md`）。

## 验证状态（2026-12-10，客户端 11.3.3.2）

已验证：

- 本地引擎 `100007` 停止指令在**未登录**的新连接上返回 `code=200`（两种时机各一次）；
- 日志确实只在开始/停止时写状态，另有每 5 分钟的 api 心跳（据此确定 8 分钟停滞阈值）；
- `isFreeTime`：Steam 商店/社区为 `true`，付费游戏为 `false`；`start-acc` 在时长暂停时返回 `10007`；
- 合成日志 + 真实引擎的端到端自检：空闲触发 → 提醒 → 调用停止 → `code=200`（`scripts/e2e_selftest.py`）；
- 关机拦截窗口能收到 `WM_QUERYENDSESSION` 并执行停止回调（用 PostMessage 模拟验证）；
- 普通权限可以连接引擎端口并停止，但**无法结束管理员权限的雷神进程**。

未覆盖：

- 没有在真实付费加速会话上做「停止后确认时长不再扣减」的对照实验
  （雷神以管理员运行，本会话无法操作它的窗口来开启加速）；
  建议你手动开启一次加速，点本工具「立即停止加速」，确认客户端回到「未加速」即可。
- 关机流程只做了消息级验证，没有真的重启机器。

## 参考与致谢

- [yixinin/leigodhelper](https://github.com/yixinin/leigodhelper)：账号密码 + API 暂停思路
- [luanche/leigod-auto-pause](https://github.com/luanche/leigod-auto-pause)：account_token 与 pause API
- [jiajiaxd/leigod-api](https://github.com/jiajiaxd/leigod-api)：雷神 API 资料

## 免责声明

本项目与雷神加速器官方无关，仅用于个人学习与自动化自用。使用本工具可能造成加速中断、连接异常或时长损失，风险由使用者自行承担；请遵守软件服务条款，不要用于商业用途或账号共享。
