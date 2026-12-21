# 服务器小运营 · MC 服务器认证工具

一套配套 [ServerAuthPlatform](https://www.minebbs.com/resources/serverauthplatform-v-app.18344/)（Remote 外置登录认证）的 **QQ 机器人 + 认证网页**。

> 本项目只调用 ServerAuthPlatform 的 Remote HTTP 接口，不包含、不修改、也不反编译插件本体。
> 插件版权归原作者 Stephen Zhang 所有。

## 功能

- **注册 / 设置密码**：网页填用户名和密码即可，无需 QQ 验证码
- **网页登录**：游戏内拿到登录链接 → 网页登录 → 服务器内自动解锁
- **找回密码**：网页申请 → QQ 群审批（启用机器人时）或管理员在配置页审批（禁用机器人时）
- **可视化配置页**：登录 / 绑定 / 找回密码文案、QQ 机器人、插件路径、背景图都在网页里配置
- **QQ 命令**：`/查询`、`/绑定`、`/绑定列表`、`/解绑`、`/确认`、`/拒绝`、`/服务器还活着吗`、`/MC快捷下载`

## 环境要求

- **Windows**（目前仅支持 Windows；Linux / macOS 暂未适配，可自行尝试源码部署，遇到问题请自行解决）
- Python 3.10+（`py -3` 或 `python` 可用）
- **自己的 QQ 机器人**：先到 [QQ 开放平台](https://q.qq.com) 注册开发者账号并创建一个机器人，拿到 **AppID / AppSecret**（填到配置页「机器人设置」里）。
- Minecraft 服务器已安装并配置 [ServerAuthPlatform](https://www.minebbs.com/resources/serverauthplatform-v-app.18344/)（远程认证模式）

> 没有 QQ 机器人时，可选择在启动器页面关闭机器人，网站部分可以正常使用（登录 / 绑定 / 找回密码等），只是 QQ 机器人不会上线。
> 若关闭机器人功能，找回密码的机器人找回方式将会失效，密码修改审核将会回退为最原始的人工审核。

## 快速开始

1. 安装依赖：

```bash
pip install nonebot2 nonebot-adapter-qq "nonebot2[httpx]" "nonebot2[fastapi]" mcrcon mcstatus
```

2. 双击 `start.bat`（或在项目目录下用cmd或PowerShell执行 `py start.py`）

3. 首次启动会打开配置页，按提示完成：

   - 注册管理员账号
   - 填写 QQ 机器人 AppID / AppSecret
   - 可选：填写 Minecraft 插件路径与 API Key

4. 配置完成后机器人自动启动。

> 配置页地址：`http://127.0.0.2:8080/setting`（仅本地可访问）

## 连接 Minecraft 服务器（重要）

网站和机器人只是「外部认证端」，真正拦截玩家、发放登录令牌的是 **ServerAuthPlatform 插件**。两者靠 HTTP 对接。

### 1. 安装插件

把 `ServerAuthPlatform` 的 `.jar` 放进服务器 `plugins\` 目录，启动一次服务器生成配置。

### 2. 配置插件（`plugins\ServerAuthPlatform\config.yml`）

把插件切换到 **remote（外置登录验证）** 模式，并让它指向本工具：

```yaml
auth:
  mode: remote
  remote:
    api-url: "http://127.0.0.1:<你自己设的网站端口>"                    # 插件访问网站用,同机(推荐)用 127.0.0.1，跨机用内网或公网
    api-key: "换成你自己的密钥"                                         # 要和配置页「插件 API Key」一致
    server-id: "server-1"
    poll-interval: 5
    login-url: "http://你的公网或穿透地址:端口/login?token={token}"      # 玩家浏览器访问用
    https-only: false
```

**这里有两个地址，作用完全不同，不要填混：**

| 配置项 | 谁访问它 | 怎么填 |
|---|---|---|
| `api-url` | **插件**（MC 服务器进程）访问网站 | 同机可用 `http://127.0.0.1:<你自己设的网站端口>`；跨机用内网/公网地址 |
| `login-url` | **玩家浏览器**访问 | **必须是玩家能打开的公网地址**（frp / 内网穿透 / 已过白的域名），不能填 `127.0.0.1` |

> 除腐竹本人（在服务器主机上玩）之外，其他玩家都不在服务器那台机器上，所以 `login-url` 必须是公网可达的地址；只写 `127.0.0.1` 的话，玩家点开链接会打不开。 
> `login-url` 里的 `{token}` 必须保留，插件会把令牌替换进去。
> **同机部署（常规）**：网站、机器人、MC 服务器在同一台机器时，`api-url` 填 `http://127.0.0.1:<端口>`、`https-only: false` 即可——流量走本机回环，不出网卡，安全且不占隧道；只有 `login-url` 需要公网地址。
> **跨机 / 公网部署**：`api-url` 走公网时必须配 HTTPS 并设 `https-only: true`，否则 `api-key` 明文过网等于交出认证系统控制权。
> 认证模式：本工具的网站 / 机器人依赖插件的 **remote（Remote 外置登录）接口**。如果你的插件版本还支持 other 模式（local / both 等），可以按需组合，但外置登录这部分必须走到 remote 的 HTTP 接口上。具体以插件文档为准。

### 3. 在配置页填两项

打开本工具配置页 →「机器人设置」：

- **插件 API Key**：填和插件 `api-key` **一模一样**的值
- **玩家ID库路径**：填插件 `data.db` 的完整路径，例如
  `<你的服务器目录>\plugins\ServerAuthPlatform\data.db`

### 4. 生效

改完插件配置后，在服务器控制台执行 `/authadmin reload`，或重启服务器。

### 验证是否连通

1. 游戏内执行 `/remote`，聊天栏出现可点击的登录链接 → 说明插件已连上网站
2. 点击链接打开网页、登录 → 回到游戏自动解锁

如果 `/remote` 提示请求失败，检查：`api-url` 是否可达（浏览器能打开 `http://地址:8080/auth/ping`）、`api-key` 是否两边一致。

## 使用说明

### 管理员首次配置

配置页分为五个标签：

| 标签 | 内容 |
|---|---|
| 基础设置 | 登录页标题/按钮文字、绑定页提示与 QQ 群号、找回密码开关与时限、背景图上传 |
| 管理员账户 | 修改管理员账号 / 密码 |
| 机器人设置 | QQ 机器人 AppID / AppSecret、管理员 openid、SAP 玩家ID库路径、插件 API Key、插件目录 |
| 找回密码审批 | 禁用机器人时，管理员在此通过 / 拒绝找回密码申请 |
| 插件设置 | 在线读取并编辑 ServerAuthPlatform 的 `config.yml` |

### 玩家使用流程

**1. 注册（设置密码）**

1. 在游戏内执行 `/remote`（或点击插件提供的登录链接）
2. 打开网页，进入绑定页，填写游戏 ID 与密码
3. 提交后注册完成（无需 QQ 验证码），之后用该账号登录

**2. 登录**

1. 游戏内执行 `/remote` 拿到登录链接
2. 打开网页，输入游戏 ID 和密码登录
3. 网页提示成功 → 服务器内自动解锁

**3. 找回密码**

1. 网页点「找回密码」，生成审批申请
2. 审批：
   - 启用机器人：QQ 群内 @机器人 发送 `/重置通过 <审批码>` 或 `/重置拒绝 <审批码>`
   - 禁用机器人：腐竹在配置页「找回密码审批」里点通过 / 拒绝
3. 通过后回网页设置新密码

### QQ 命令

| 命令 | 权限 | 说明 |
|---|---|---|
| `/绑定 <6位验证码>` | 所有人 | 绑定网页生成的验证码 |
| `/查询` | 管理员 | 查看绑定关系与待确认申请 |
| `/绑定列表` | 管理员 | 查看全部绑定 |
| `/解绑 <游戏ID>` | 管理员 | 解除绑定 |
| `/确认 [token]` | 绑定成员 | 确认登录申请 |
| `/拒绝 [token]` | 绑定成员 | 拒绝登录申请（RCON 踢出） |
| `/通过 <token>` | 管理员 | 直接通过登录申请 |
| `/重置通过 <审批码>` | 绑定成员 | 通过密码重置 |
| `/重置拒绝 <审批码>` | 绑定成员 | 拒绝密码重置 |
| `/服务器还活着吗` | 所有人 | 查询服务器状态 |
| `/MC快捷下载` | 所有人 | 发送客户端下载链接 |

> QQ 官方机器人只接收「@机器人」的群消息。

## 目录

```
.
├── bot/                 QQ 机器人（NoneBot2）
│   ├── plugins/         插件（mc_manage / server_situation / db）
│   └── .env.prod        驱动配置（QQ 配置在数据库里）
├── web/                 网站（登录 / 绑定 / 找回密码 / 配置页）
├── start.py          一键启动器
├── start.bat
├── LICENSE
└── README.md
```

## 数据

所有用户数据统一保存在项目根 `data/`：`data/mc_bot.db`（首次运行自动创建，含管理员账号、QQ 机器人配置、绑定关系、密码哈希等）、`data/certs/`（HTTPS 证书）、`data/site_defaults.py`、`data/background/`（背景图）和 `data/launcher.json`。旧位置（`bot/data/`、`web/certs/`、`web/site_defaults.py`、根目录 `launcher.json`）的数据会在启动时自动迁移过来。数据不会上传到任何服务器。

## 测试与反馈

作者时间精力有限，无法覆盖所有使用场景下的测试；工具的功能与边界情况需要依靠大家在使用中一起验证。

如果你遇到 bug、异常或兼容问题，欢迎通过 GitHub Issues 反馈（请尽量附上复现步骤、相关日志或截图）。反馈前请先确认不是自己的配置问题。请勿在公开场合泄露管理员密码、API Key、QQ 机器人 AppSecret 等敏感信息。

> 本项目为独立第三方工具，重要数据（尤其是 `data/` 目录和 MC 服务器存档）请自行做好备份。

## 下载

GitHub Releases 提供两种包：

| 文件 | 说明 |
|---|---|
| `mc-server-ops-tool.portable.zip` | **便携版**（内置 Python 运行时），解压即用 |
| `mc-server-ops-tool.original.zip` | **源码版**（无运行时），需自己安装 Python 与依赖（见「快速开始」） |

> 文件名不带版本号，具体版本以 Release 为准：带 `.portable` 的是便携版，带 `.original` 的是源码版。

## 来源与致谢

- 插件名称：ServerAuthPlatform
- 原作者：Stephen Zhang
- 发布页：<https://www.minebbs.com/resources/serverauthplatform-v-app.18344/>

本工具中的网站与 QQ 机器人是**配套该插件 Remote 模式的独立实现**，并非插件官方组件。

> 本工具为独立第三方项目，与 ServerAuthPlatform 插件作者**无隶属关系**；插件本身及其版权归原作者所有，详见原插件发布页面。


## 旧版本与 Release

- 一般**不删除旧的版本包**（Release 资产保留），方便需要时回退或对照；
- 只有某版本存在**高危漏洞**时，才会删除该版本的 Release 资产，并在更新日志里说明原因。

## 许可证

[MIT](LICENSE)
