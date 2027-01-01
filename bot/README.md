# QQ 机器人（NoneBot2）

基于 NoneBot2 + `nonebot-adapter-qq` 的 QQ 官方机器人，用于 Minecraft 服务器的账号登录认证、账号绑定、密码重置与状态查询。

- **启动/关闭**：由主站启动器 `start.py`（本目录上一级）的「启用 QQ 机器人」统一控制（守护模式 `guard_bot.py`，崩溃/掉线自动重启）；也可手动运行 `python guard_bot.py`。
- **配置**：AppID / AppSecret、超级管理员、通知群等由配置页「机器人设置」写入数据库；机器人目录不需要写死本机路径。
- **端口**：机器人认证接口由启动器设置（默认正式 8081、测试 8082），与网站端口分开。
- **数据存储**：所有状态存 SQLite：`data/mc_bot.db`（Python 标准库 `sqlite3`，无需额外依赖）。主要数据表（以 `plugins/db.py` 实际建表为准）：

| 表 | 内容 |
|---|---|
| `config` | 共享配置（QQ 机器人配置、通知群、管理员、`site.*` 网站配置项等） |
| `credentials` | 网页登录密码哈希（PBKDF2-HMAC-SHA256） |
| `binds` | MC 账号 → 绑定成员 openid |
| `name_history` | 游戏 ID 曾用名 |
| `login_logs` | 玩家登录记录 |
| `reset_requests` | 找回密码审批 |
| `id_changes` | 自助修改游戏 ID 记录 |
| `admin_sessions` | 管理员登录会话 |

首次启动自动建表。

## 插件

- `plugins/mc_manage.py`：登录认证 API、账号绑定、密码重置、自助改游戏 ID、RCON 管理等
- `plugins/server_situation.py`：服务器状态查询
- `plugins/db.py`：SQLite 数据层

## 文档

See [NoneBot2 Docs](https://nonebot.dev/)
