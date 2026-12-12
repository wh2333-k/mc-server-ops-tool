# 服务器小运营 · MC 服务器认证工具

一套配套 [ServerAuthPlatform](https://www.minebbs.com/resources/serverauthplatform-v-app.18344/)（Remote 外置登录认证）的 **QQ 机器人 + 认证网页**。

> 本项目只调用 ServerAuthPlatform 的 Remote HTTP 接口，不包含、不修改、也不反编译插件本体。
> 插件版权归原作者 Stephen Zhang 所有。

## 功能

- **账号绑定**：网页生成 6 位验证码 → QQ 群内 `/绑定 <验证码>` 自动绑定
- **网页登录**：游戏内拿到登录链接 → 网页登录 → 服务器内自动解锁
- **找回密码**：网页申请 → QQ 群内审批 → 重置密码
- **可视化配置页**：登录 / 绑定 / 找回密码文案、QQ 机器人、插件路径都在网页里配置
- **QQ 命令**：`/查询`、`/绑定`、`/绑定列表`、`/解绑`、`/确认`、`/拒绝`、`/服务器还活着吗`、`/MC快捷下载`

## 环境要求

- Windows
- Python 3.10+（`py -3` 或 `python` 可用）
- 一个 QQ 官方机器人（[QQ 开放平台](https://q.qq.com) 创建，拿 AppID / AppSecret）

## 快速开始

1. 安装依赖：

```bash
pip install nonebot2 nonebot-adapter-qq "nonebot2[httpx]" "nonebot2[fastapi]" mcrcon mcstatus
```

2. 双击 `启动工具.bat`（或 `python 启动工具.py`）

3. 首次启动会打开配置页，按提示：

   - 注册管理员账号
   - 填写 QQ 机器人 AppID / AppSecret
   - 可选：填写 Minecraft 插件路径与 API Key

4. 配置完成后机器人自动启动。

> 配置页地址：`http://127.0.0.2:8080/setting`（仅本地可访问）

## 目录

```
.
├── bot/                 QQ 机器人（NoneBot2）
│   ├── plugins/         插件（mc_manage / server_situation / db）
│   └── .env.prod        驱动配置（QQ 配置在数据库里）
├── web/                 网站（登录 / 绑定 / 找回密码 / 配置页）
├── 启动工具.py          一键启动器
├── 启动工具.bat
├── LICENSE
└── README.md
```

## 数据

所有数据保存在 `bot/data/mc_bot.db`（首次运行自动创建），包含管理员账号、QQ 机器人配置、绑定关系、密码哈希等，不会上传到任何服务器。

## 便携版

如需「免安装 Python」的分发版本（内置运行时），见 GitHub Releases。

## 来源与致谢

- 插件名称：ServerAuthPlatform
- 原作者：Stephen Zhang
- 发布页：<https://www.minebbs.com/resources/serverauthplatform-v-app.18344/>

本工具中的网站与 QQ 机器人是**配套该插件 Remote 模式的独立实现**，并非插件官方组件。

## 许可证

[MIT](LICENSE)
