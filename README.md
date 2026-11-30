# Langlobal Agent 更新

[PM 完整安装包](https://github.com/freanocank/langlobal-agents-workshop-update/releases/tag/workshop-2026.11.30.1) · [美术、资源和销售完整包](https://github.com/freanocank/langlobal-agents-workshop-update/releases/tag/workshop-2026.11.27.1) · [Latest 增量更新](https://github.com/freanocank/langlobal-agents-workshop-update/releases/latest)

- 首次安装或需要恢复时，选择自己部门和系统的 `-full.zip`。各部门均提供 Windows x64 与 Apple 芯片 Mac 完整包。PM 的新完整包包含 0.23.5 网页对话、LQA 表格校验和 LQA 日报同步，第一次打开网页即可使用。知识库和项目专属资料可在本机配置。
- 已有 0.23.4 或 0.23.5 便携版时，可运行更新器直接从 GitHub 原地升级。更新器按本机安装身份选择资产并校验 SHA-256。现有配置、会话和工作资料留在安装目录的 `data/`。

0.14.0、0.18.2 等旧版还能对话时，把下面的提示词发给你平时用的 Agent。它会自行下载同部门的完整包、校验并解压，在旧目录旁准备新版。初次迁移会下载约 550 MB。旧安装和资料保留在原目录，兼容的会话、知识库和自定义技能会复制到新目录。

```text
请把当前的 Langlobal Agent 更新到公开更新仓的 Latest（最新发布版）。

先根据当前启动器和包内标识核对安装目录、部门和操作系统。请自动把 https://raw.githubusercontent.com/freanocank/langlobal-agents-workshop-update/main/workshop_update.py 下载到临时目录，用当前包内的 Python 执行，参数为 --root "<当前安装目录>" --open。如果遇到较早的版本，让更新器下载对应的完整包并自动迁移，等它完成。

保留旧安装里的会话、知识库、自定义技能和配置。请告诉我更新结果、部门、版本和该打开的启动器位置。如果识别不到安装目录或部门，请先问我。兼容版本原地更新后，提醒我等当前任务结束再重开 Agent。迁移到新目录时，请使用新目录里的启动器。
```

技术入口为本仓的 `workshop_update.py`。默认拉取 Latest，验收时传管理员提供的 `--release <标签>`。已经处于兼容版本的包也可用包内 Python 运行 `scripts/workshop_update.py --root <安装目录>`。

原地更新完成后，等当前任务结束，关闭聊天页并重新打开原启动器。早期版本迁移完成后，从更新器给出的新启动器打开 Agent。从 0.23.4 升级时，启动器会联网下载剩余文件，完成后打开模型确认页。已安装 2026.11.28.5 的同事会收到更新后的启动器和使用说明。

Windows 双击带 Langlobal logo 的 **Start Agent**，macOS 双击 **setup.command**。已有 Windows 旧安装升级后先打开一次原启动器，安装目录会出现 **Start Agent**。每次启动在浏览器确认对话模型，默认是 DeepSeek Flash。Windows 和 macOS 的安装目录会随更新同步 `使用说明.html`。启动页和 Langlobal Agent 聊天页默认使用简体中文，均可切换英文。

美术和销售版用户可在网页的「设置 → 工具与密钥 → Embedding」修改知识库 API 地址和 Key。

PM 版内置 LQA 表格校验和 LQA 日报同步。项目配置和工作资料由有权限的同事在本机提供。

上游 Webapp 由 Nous Research 开发，使用 [MIT 许可证](LICENSE.hermes)。
