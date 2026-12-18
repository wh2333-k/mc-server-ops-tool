# 服务器小运营 工具（便携版）

自带 Python 运行时，双击 `服务器小运营工具.exe` 即可使用，无需安装 Python。

## 第一次使用

1. 双击 `服务器小运营工具.exe`
2. 第一次启动会自动打开配置页并提示配置：
   - 注册管理员账号
   - 填写 QQ 机器人 AppID / AppSecret
   - 可选：填写 Minecraft 插件路径与 API Key
3. 配置完成后，机器人会自动启动

## 日常使用

双击 `服务器小运营工具.exe` 即可同时启动网站和机器人；关闭窗口即全部停止。

## 配置

所有配置（网站文案、QQ 机器人、插件路径等）都在网站配置页：

```
配置页链接（需要先启动工具）：http://127.0.0.2:8899/setting
```

数据保存在 `app\bot\data\mc_bot.db`（首次运行自动创建）。

## 目录

```
portable\
├── 服务器小运营工具.exe    启动器
├── start.py            启动器源码
├── runtime\               内置 Python 3.15
├── app\
│   ├── bot\               QQ 机器人（NoneBot2）
│   └── web\               网站
└── README.md
```

## 来源与致谢

本工具以 **ServerAuthPlatform** 服务器账号认证插件为基础（Remote 外置登录认证）：

- 插件名称：ServerAuthPlatform
- 原作者：Stephen Zhang
- 发布页：<https://www.minebbs.com/resources/serverauthplatform-v-app.18344/>

本工具中的网站与 QQ 机器人是**配套该插件 Remote 模式的独立实现**，并非插件官方组件；插件本身的版权归原作者所有。

## 注意

- **需要自己的 QQ 机器人**：请先到 [QQ 开放平台](https://q.qq.com) 注册开发者账号并创建一个机器人，拿到 **AppID / AppSecret**，填到配置页「机器人设置」里。没有机器人时网站可以正常使用（登录 / 绑定 / 找回密码等），但 QQ 机器人不会上线。
- 首次启动需要联网（QQ 机器人连接腾讯网关）。
- 机器人与网站都用配置页里的数据库配置，`.env.prod` 不需要填写。

## 旧版本与 Release

- 一般**不删除旧的版本包**（Release 资产保留），方便需要时回退或对照；
- 只有某版本存在**高危漏洞**时，才会删除该版本的 Release 资产，并在更新日志里说明原因。
