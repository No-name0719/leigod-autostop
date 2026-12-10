# 雷神加速器逆向记录与可行性结论

> 记录时间：2026-12-10，客户端版本 11.3.3.2（`client_version`），引擎 2.1.26.1。
> 所有结论均来自本机实测：日志、进程、`ws://127.0.0.1:10908` 控制通道、客户端 HTTP 流量。

## 1. 问题本质

雷神加速器的「加速」不是由界面窗口维持的，而是由后台引擎进程维持的会话。
用户直接退出客户端（或界面被关闭）时，引擎/服务端会话可能仍在，**加速时长继续被扣除**。
官方在退出确认框里也提示：「您还没有暂停时长，直接退会导致时长流失哦~」。

因此需要外部程序做两件事：
1. 在合适的时机向引擎下发**停止加速**指令（等价于点击界面上的「停止加速」）；
2. 在界面已经退出、日志不再更新时，仍能识别风险并兜底处理。

## 2. 客户端日志（最可靠的本地信号）

### 2.1 位置与格式

```
<安装目录>\resources\llogs\main-<年>-<月>-<日>.log     # 月/日不补零，如 main-2026-12-3.log
<安装目录>\resources\llogs\socket-<日期>.log            # 与本地引擎的通信记录
<安装目录>\resources\llogs\http-<日期>.log              # HTTP 请求/响应（含 account_token）
<安装目录>\resources\llogs\debug-<日期>.log             # 命名管道等
```
本机安装目录：`D:\games\helper\LeiGod_Acc`。

行格式：

```
[21712][2026-12-03 23:19:18.701] [debug] notify [accelerating-status-change] {"id":"109","status":"running",...}
```

`status` 取值：
- `before-start`：开始加速前的准备态（会紧接着变成 `running` 或 `normal`）
- `running`：**正在加速**
- `normal`：**已停止加速**

同一条 JSON 里还包含：`option.game_id`、`option.game_name`、`option.show_name`（线路名）、
`option.isFreeTime`（是否免费时长，Steam 商店/社区为 `true`）、`area_id`、`line_id` 等。

### 2.2 关键结论：状态只在启动/停止时记录

实测 129 行日志覆盖 23:18–00:14，其中只有 8 条 `accelerating-status-change`，
全部紧跟在 `start-acc` / `stop-acc` 之后。

但客户端**每 5 分钟**会写一条心跳式日志：

```
[debug] api map resolved: pollerapi=https://pollerapi.leigod.com, ...
```

因此：
- **日志文件 mtime 持续更新 ≠ 正在加速**，只能说明客户端还活着；
- **最后状态 = `running` 且日志超过 ~6 分钟没有新行** ⇒ 客户端进程已经退出/日志写入中断，
  但服务端会话很可能仍在（这正是「关掉软件还在扣时长」的场景）。

监控程序据此取 8 分钟作为「日志停滞」阈值（5 分钟心跳 + 3 分钟余量，可配置）。

### 2.3 日志滚动的坑

客户端启动时会删除旧日期日志，只保留当天；文件名月/日不补零。
读取端必须每次重新定位最新的 `main-*.log`，并处理「文件被删除/截断/日期切换」。

## 3. 本地引擎控制通道（停止加速的关键）

### 3.1 拓扑

`leishenSdk.exe` 在 `0.0.0.0:10908` 监听 WebSocket（`ws://127.0.0.1:10908`），
客户端主进程（Electron）连上去做 RPC，同时每 5 秒发一次 `heartbeat`。
引擎与 UI 是两个进程，UI 退出不必然结束引擎。

### 3.2 协议（JSON，按 `id` 匹配响应）

| method | 含义 | 备注 |
| --- | --- | --- |
| 100006 | start-acc | 参数为完整游戏/线路信息；需要有效登录态 |
| **100007** | **stop-acc** | `{"game_id": -1, "_reason": "other", "reason": {"code":555,"message":"other"}}`，`game_id=-1` 表示停全部 |
| 100008 | notify | 加速状态、延迟、事件推送（服务端 → 客户端） |
| 100009 | 通用查询 | 已知 cmd：`query_nn_acc`（返回 `is_onacc`）、`local-installed-games` |
| 100014 | 登录 | `{"token": "<account_token>"}` |
| 100019 | launch-local-game | 启动本地游戏 |
| 100020 | 初始化/订阅 | |
| 100030 | get-stop-acc-data | 停止前取统计数据 |

### 3.3 实测：停止指令无需登录态

```text
15:29:26  send {"method":100007,"param":{"game_id":109,...}} → {"code":200,"data":{"game_id":109}}
15:30:12  send {"method":100007,"param":{"game_id":109,...}} → {"code":200,"data":{"game_id":109}}
```
两次都在**没有先发送 100014 登录**的新连接上成功，说明停止加速是本地安全操作，不受账号鉴权限制。
对比：同一连接发 `100006` 会返回 `{"code":500,"describe":"token无效"}`。

这意味着监控程序**不需要账号密码、不需要 token** 就能停加速，只依赖引擎进程在跑。

### 3.4 未登录/引擎不在时的限制

- 引擎进程（`leishenSdk.exe`）不在 → 10908 端口不存在，本地无法停加速；
- 引擎运行但界面退出 → 仍可连接并下发 100007（本工具的核心兜底路径）。

## 4. HTTP API（可选增强，不作为主路径）

客户端会周期性请求：

```
POST https://api1.leigod.com/client/pause/status          # 每 10 分钟，查询/操作“暂停时长”
POST https://api1.leigod.com/client/recover               # 恢复时长
POST https://secapiv11.leigod.com/client/user/time/status # 时长状态
GET  https://secapiv11.leigod.com/client/user/speed/stats
```

请求体加密方式已复刻（`@leigod/crypto`，RC4 密钥 `abc`）：

```python
cipher = base64( RC4( raw_deflate(json), key=b"abc") )
json   = inflate( RC4( base64decode(cipher), key=b"abc") )   # 响应用 zlib 包装
```

实测 `time/status` 返回：

```json
{"code":0,"msg":"成功","ts":1796888115,
 "data":{"id":0,"next_send_heart":86406,"time_status":0,"minutes":0,"is_notice":0}}
```

`account_token` 明文出现在 `http-*.log` 的 query 里（有效期约 7 天），可从日志自动读取。

**局限**：
- 没有「停止加速」的远端接口，加速会话只能由引擎结束；
- `pause/status` 的请求体 schema 尚未完全确认，且「暂停时长」是账号级状态（活动时长可能不可暂停），
  误用会导致用户下次无法开始加速（实测 `start-acc` 报 `10007 时长暂停中`，客户端需先 `recover-user-time`）。
- 因此 v1 **不自动调用暂停/恢复**，只把它保留为诊断能力。

## 5. Steam 免费加速

日志中的 `option.isFreeTime` 是客户端自己的计费标记：

- `game_id=109`（Steam商店|社区）：`"isFreeTime":true` → 不消耗时长；
- `game_id=8712`（杀戮尖塔2）：`"isFreeTime":false` → 消耗时长。

客户端在免费加速时会显示免费标识。因此「仅 Steam 加速」可以安全忽略（默认不自动停止）。
注意：这只覆盖「Steam 商店/社区」本身；在 Steam 里启动的具体游戏仍按付费游戏计费。

## 6. 需求可行性结论

| 需求 | 结论 | 实现方式 |
| --- | --- | --- |
| 周期监控 + 15 分钟无操作提醒 | ✅ | 日志 + 引擎探活 + `GetLastInputInfo`，托盘气泡提醒 |
| 最后状态加速但日志长时间不更新 | ✅ | 8 分钟停滞阈值 + 引擎探活；能停则停，停不了升级告警 |
| 判断用户是否真的在玩 | ✅（启发式） | 空闲时长 + 前台全屏窗口 + 配置的游戏进程名单 |
| 仅 Steam 加速时不管 | ✅ | `isFreeTime`/`game_id=109`，默认跳过 |
| 关机和自动停止 | ✅（有边界） | 主程序隐藏窗口拦截 `WM_QUERYENDSESSION`，先停加速再放行；引擎先死时无法本地停止，需靠日志/API 事后确认 |
| 定时调度停止 | ✅ | 内置每日定时 + 可选 Windows 计划任务保活 |
| 提供简单窗口 | ✅ | PyQt5 单窗口 + 托盘 |

## 7. 其他工程约束

- 雷神客户端以**管理员权限**运行，普通权限进程无法结束它（`taskkill` 返回 Access denied）；
  但普通权限可以连接 `127.0.0.1:10908` 并下发停止指令，所以本工具**不需要管理员权限**。
- 日志中的中文可能因客户端编码问题出现乱码（GBK/UTF-8 双重编码），程序只依赖 `game_id` 等 ASCII 字段。
- 客户端升级可能改变日志格式/端口/协议，程序需把路径与端口做成可配置并提供「协议自检」。
