# 雷神计时守护（LeigodAutoStop）

雷神加速器的剩余时长是**账号级倒计时**：只要没点「暂停时长」，即使没有加速、甚至关掉客户端，时长也一直在走。
这个小工具常驻托盘，周期性读取客户端日志和账号计时状态，在**长时间无操作、客户端异常退出、关机、定时点**到达时自动**暂停计时**（加速随之结束），需要玩时再恢复。

> 非官方工具，不修改客户端文件、不保存账号密码，普通权限运行，仅复用客户端日志里的 `account_token` 调官方计时接口。Windows 10/11 + 雷神 11.3.x 实测。

![主界面](docs/ui-preview.png)

## 官方提醒方式（建议同时开启）

雷神官方已经提供了「时长未暂停微信提醒」：关注「雷神加速器」公众号并绑定账号后，
**超过 24 小时未暂停会通过公众号推送通知**，减少忘记暂停造成的浪费。

![官方微信提醒](docs/official-wechat-reminder.png)

本项目只是在你忘记暂停时多做一层兜底，**不能替代官方提醒**，也做不到 100% 及时。

## 功能

| 功能 | 行为 |
| --- | --- |
| 周期监控 | 每 2 秒读取日志/空闲/进程；账号计时状态约 15 秒刷新一次，操作后立即更新 |
| 空闲提醒 | 连续 15 分钟（可配）无键鼠操作时弹托盘提醒 |
| 空闲暂停计时 | 提醒后再等 5 分钟仍无人，自动暂停账号计时（并结束加速） |
| 异常退出兜底 | 日志最后状态是「加速中」但 8 分钟没有新日志，判定客户端可能已退出，无人使用时暂停计时 |
| 是否真在玩 | 前台全屏窗口 / 配置的游戏进程 + 低空闲，避免误暂停正在游戏的人 |
| 自动开启时长 | 检测到「开始加速被时长暂停拦截」（日志 `code=10007`）时自动开启时长，并提示重新点加速；不提供手动「恢复」按钮 |
| 关机暂停 | 拦截 `WM_QUERYENDSESSION`，关机/重启前暂停计时（避免关机期间继续扣时长） |
| 每日定时 | 可配置多个时间点（如 `03:00`），到点自动暂停计时 |
| 托盘常驻 | 关闭窗口隐藏到后台；托盘可暂停计时、暂停监控、退出；托盘菜单或设置里可关闭托盘图标，程序仍在后台运行 |
| 开机自启 | 可选写入当前用户 Run 键，带 `--minimized` 静默启动 |

## 快速开始

### 安装版（推荐）

到 [Releases](https://github.com/No-name0719/leigod-autostop/releases/latest) 下载 `LeigodAutoStop-Setup-1.0.5.exe`：

1. 双击安装（当前用户，**不需要管理员权限**），默认装到 `%LOCALAPPDATA%\Programs\LeigodAutoStop`；
2. 安装程序会关闭正在运行的本工具，创建开始菜单和可选的桌面快捷方式，并注册卸载项；
3. 从开始菜单/桌面启动，首次启动自动探测雷神安装目录，找不到就在「设置 → 雷神路径」里手动指定。

> 仓库不包含编译产物（`dist/` 已 gitignore），请使用 Release 安装包或按下面的步骤自行构建。

### 源码运行

源码仓库**不包含 `dist\` 构建产物**，需要 Python 3.10+：

```powershell
python -m pip install -r requirements.txt
python -m leigod_autostop
```

缺少 PyQt5 等依赖时，启动会直接提示安装命令，而不是抛原始 traceback。首次使用可先跑 `python -m leigod_autostop --diagnose` 确认能定位到雷神。

## 关键事实（实测，2026-12-10）

1. **剩余时长是账号级的**：连续采样 `expired_time_stamp`，18 秒减少了 18 秒，期间没有任何加速任务。
2. **停止加速 ≠ 停止计时**：客户端 `100007 stop-acc` 只结束加速会话，`pause_status` 仍为 0，时长继续走。
3. **暂停计时才是开关**：`POST /client/pause` 后 `pause_status` 从 0 变 1，剩余时长不再减少；`POST /client/recover` 恢复。
4. **暂停后无法直接开始加速**：客户端报 `startAcc error code=10007 时长暂停中`，本工具监听到这条日志后会自动开启时长。
5. 加速状态只在开始/停止时写日志，另有每 5 分钟一次心跳；因此「最后状态 running + 日志 8 分钟没更新」可判定客户端已退出。
6. 客户端以管理员权限运行：普通进程既结束不了它，也操作不了它的窗口，但可以读取日志、连接本地引擎端口。

## 计时接口

```
POST https://api1.leigod.com/client/pause/status   # 查询：pause_status 0 计时中 / 1 已暂停
POST https://api1.leigod.com/client/pause          # 暂停计时
POST https://api1.leigod.com/client/recover        # 恢复计时
Content-Type: text/plain
Body: base64(RC4(raw_deflate("{}"), key="abc"))
```

`account_token` / `hardware_id` 直接从客户端 `http-*.log` 的请求 query 里读取（不落盘、不上传）；
token 约 7 天有效，客户端运行时每 10 分钟刷新一次日志，本工具会重新读取。

## 它怎么判断

1. **加速事件**：解析 `resources\llogs\main-<日期>.log` 的 `accelerating-status-change`（running/normal）。
2. **计时状态**：每 60 秒（后台线程）查一次 `/client/pause/status`，显示剩余时长与是否暂停。
3. **空闲**：`GetLastInputInfo`，锁屏时间也计入。
4. **是否在玩**：前台窗口全屏 + 配置的游戏进程名单 + 空闲 < 5 分钟。
5. **动作**：空闲达到阈值 → 提醒 → 再等宽限期 → 暂停计时；暂停成功后附带发一次 `100007` 清理加速会话（失败不影响计时已暂停）。
6. **开启时长**：用户尝试开始加速被 `10007` 拦截时自动调用 `/client/recover`；不提供手动恢复按钮。

## 设置项

配置保存在 `%APPDATA%\LeigodAutoStop\config.json`：

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `idle_remind_minutes` | 15 | 无操作多久后提醒 |
| `repeat_remind_minutes` | 10 | 提醒重复间隔 |
| `auto_stop_enabled` | true | 空闲后自动暂停计时 |
| `auto_stop_grace_minutes` | 5 | 提醒后额外等待多久再暂停 |
| `stale_minutes` | 8 | 日志停滞判定阈值 |
| `pause_time` | true | 允许调用计时接口（关闭则退化为只停加速） |
| `auto_resume_on_blocked` | true | 开始加速被暂停拦截时自动开启时长 |
| `stop_on_shutdown` | true | 关机/重启前暂停计时 |
| `schedule_enabled` / `schedule_times` | false / `["03:00"]` | 每日定时暂停 |
| `game_processes` | `[]` | 额外游戏进程名（子串匹配，如 `GTA5.exe`） |
| `start_with_windows` | false | 开机自启 |
| `minimize_to_tray` | true | 关闭窗口隐藏到后台（不退出） |
| `show_tray_icon` | true | 是否显示托盘图标；关闭后窗口在后台时不显示图标，程序仍在后台运行 |
| `engine_port` | 10908 | 本地引擎端口 |
| `leigod_dir` / `log_dir` | 空 | 手动指定安装目录/日志目录 |

## 命令行

```text
python -m leigod_autostop                启动窗口
python -m leigod_autostop --minimized    最小化到托盘
python -m leigod_autostop --stop-now     只暂停一次计时（适合计划任务）
python -m leigod_autostop --diagnose     打印安装目录、客户端版本、日志、进程、引擎连通性（含排查提示）
```

### 环境变量（排障用）

| 变量 | 作用 |
| --- | --- |
| `LEIGOD_HOME` | 直接指定雷神安装目录，优先级高于进程/注册表探测 |
| `LEIGOD_AUTOSTOP_CONFIG` | 指定配置文件路径（默认 `%APPDATA%\LeigodAutoStop\config.json`） |
| `LEIGOD_AUTOSTOP_STATE` | 指定状态文件路径（默认 `%APPDATA%\LeigodAutoStop\state.json`） |

```powershell
$env:LEIGOD_HOME='D:\tool\LeiGod_Acc'
python -m leigod_autostop --diagnose
```

### 安装目录探测顺序

1. 设置里的 `leigod_dir`（GUI「设置 → 雷神路径」）；
2. 环境变量 `LEIGOD_HOME`；
3. 正在运行的 `leigod.exe` 进程路径；
4. 卸载注册表 `HKCU/HKLM/WOW6432Node ...\Uninstall`：`DisplayName` 匹配「雷神 / Leigod」，读取 `InstallLocation` 或 `DisplayIcon`；
5. 内置常见目录。

第 3、4 步拿到的候选目录都会用「`leigod.exe` + `resources`」再校验一次；注册表里的 `InstallLocation` 可能已过期，不会直接采信。

> 客户端版本以安装目录 `version_f.txt` 为准（`--diagnose` 的 `client_version`）；注册表 `DisplayVersion` 可能滞后，例如本机注册表是 11.2.1.8、文件是 11.3.3.2。

用计划任务兜底：

```powershell
schtasks /Create /TN "LeigodAutoStop-Daily" /TR "\"D:\path\LeigodAutoStop.exe\" --stop-now" /SC DAILY /ST 03:00 /F
```

## 构建与测试

仓库**不包含 CI 配置**，Release 安装包在本地构建：

```powershell
python -m pip install -r requirements.txt pyinstaller

# 1) 单文件便携版 -> dist\LeigodAutoStop.exe
powershell -ExecutionPolicy Bypass -File scripts\build.ps1

# 2) onedir 版（安装包使用，启动更快）-> dist\onedir\LeigodAutoStop\
powershell -ExecutionPolicy Bypass -File scripts\build.ps1 -Onedir

# 3) NSIS 安装包 -> dist\LeigodAutoStop-Setup-1.0.5.exe
#    需要 NSIS 3.x；可设置环境变量 NSIS_DIR 指向含 makensis.exe 的目录
powershell -ExecutionPolicy Bypass -File scripts\build-installer.ps1

python -m pytest -q                 # 52 个单元测试
python scripts/e2e_selftest.py      # 合成日志 + 真实计时接口：暂停 -> 校验 -> 恢复
```

## 常见问题

**`--diagnose` 输出 `install_dir: null` / 找不到雷神？**
先看输出的 `hints`：可能是没装、没启动客户端，或安装在非默认目录。可在「设置 → 雷神路径」手动指定，或设置 `LEIGOD_HOME`，或把 `leigod_dir` 写进配置文件。程序现在也会自动读卸载注册表里的安装位置。

**启动时报缺少 PyQt5 / 依赖？**
源码运行先执行 `python -m pip install -r requirements.txt`；安装版请重新安装 Release 包。`--diagnose` 不依赖 PyQt5，可以先用它定位环境问题。

**暂停计时后，雷神页面上的时间还在跳？**
客户端页面是**本地倒计时**，它不知道外部程序已经暂停了计时；点一下页面里的「停止加速/暂停时长」、切换页面或重启客户端后会同步成真实剩余时长。
服务端时长在你调用暂停的那一刻就已经冻结，页面跳秒只是显示滞后，不会真的多扣。本工具无法从普通权限进程强制刷新客户端页面（客户端以管理员权限运行）。

**关闭托盘图标后，程序去哪了？怎么打开/退出？**
在托盘右键菜单或设置里取消「显示托盘图标」后：主窗口在后台时图标立即消失；主窗口还开着时图标先保留，等关闭主窗口再消失。两种情况程序都仍在后台监控。再次运行 `LeigodAutoStop.exe`（或开始菜单快捷方式）会唤回已有的主窗口（图标也会随窗口出现），不会启动第二份。退出请打开窗口后用「系统 → 退出」；也可以在设置里取消「关闭窗口时隐藏到后台」，再关闭窗口。

**怎么卸载？**
Windows「设置 → 应用 → 雷神计时守护 → 卸载」，或开始菜单里右键卸载。卸载会删除程序、快捷方式和开机自启项，保留 `%APPDATA%\LeigodAutoStop` 下的配置与日志。

**为什么点了「停止加速」还在扣时长？**
因为加速和计时是两套状态。客户端按钮只结束加速会话；计时要单独「暂停时长」。本工具直接调暂停接口。

**暂停计时后怎么恢复？**
程序**不提供手动恢复按钮**。你点雷神里的「开始加速」时若被「时长暂停中」拦截（`code=10007`），本工具会自动开启时长并提示你再点一次；也可以直接在雷神客户端点「开启时长」。

**正在玩游戏会被暂停吗？**
不会。全屏游戏或配置的游戏进程且 5 分钟内有输入时不做动作。

**Steam 加速和「时长是否开启」有关系吗？**
没有。本工具只监控账号计时开关（`pause_status`）——只要没暂停，剩余时长就在走；Steam 商店/社区的 `isFreeTime` 标记不参与判断，也不做特殊跳过。

**关机时是什么行为？**
关机消息到达时立即暂停计时，这样关机期间不会继续扣；下次开机若开机自启，检测到你开始加速会自动恢复。

**需要管理员权限吗？**
不需要。读日志、连本地引擎、调计时接口都可普通权限完成。

**客户端升级后失效怎么办？**
先跑 `--diagnose` 看路径/端口；接口或日志格式变化需要更新解析（见 `docs/research.md`）。

## 验证状态

已验证：

- `POST /client/pause` 使 `pause_status` 0→1，剩余时长不变；`/client/recover` 恢复为 0（真实账号，两次）；
- 空闲触发的端到端自检：合成日志 → 提醒 → 暂停 → 校验 → 自动恢复（`scripts/e2e_selftest.py`）；
- `10007 时长暂停中` 日志识别、`100007` 停止指令免登录返回 200、日志心跳/停滞规律、`isFreeTime` 标记；
- 关机拦截窗口能收到 `WM_QUERYENDSESSION`（PostMessage 模拟）。

未覆盖：

- 没有在真实付费加速进行中做「暂停后加速是否立即断开」的画面级验证（无法操作管理员权限的客户端窗口）；
- 关机流程未真的重启机器验证。

## 参考与致谢

- [yixinin/leigodhelper](https://github.com/yixinin/leigodhelper)
- [luanche/leigod-auto-pause](https://github.com/luanche/leigod-auto-pause)
- [jiajiaxd/leigod-api](https://github.com/jiajiaxd/leigod-api)

## 免责声明

本项目与雷神加速器官方无关，仅用于个人学习与自动化自用。

- 本工具**仅作辅助**：在忘记暂停/关闭时提供监控与自动暂停，不保证任何场景下都能及时、正确地停止计时；
- **不建议**开启后完全不管时长，请自行确认账号状态；
- 使用本工具造成的一切后果（包括但不限于时长损失、加速中断、连接异常、账号异常或封禁、违反服务条款等）**由使用者自行承担**，作者不承担任何责任；
- 请遵守雷神加速器的服务条款，不要用于商业用途或账号共享。
