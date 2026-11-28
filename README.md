# Langlobal Agent 更新

[完整基础包](https://github.com/freanocank/langlobal-agents-workshop-update/releases/tag/workshop-2026.11.27.1) · [Latest 增量更新](https://github.com/freanocank/langlobal-agents-workshop-update/releases/latest)

- 首次安装或需要恢复时，选择自己部门和系统的 `-full.zip`。项目管理、美术、资源和销售均提供 Windows x64 与 Apple Silicon Mac 基础包。完整包包含网页对话、运行组件和部门通用技能。知识库和项目专属资料可在本机配置。
- 已有 0.23.4 或 0.23.5 便携版时，可运行更新器直接从 GitHub 原地升级。更新器按本机安装身份选择资产并校验 SHA-256。现有配置、会话和工作资料留在安装目录的 `data/`。

已经有更新器的包可用包内 Python 运行 `scripts/workshop_update.py --root <安装目录>`。首次接入用本仓的 `workshop_update.py`。默认拉取 Latest，验收时传管理员提供的 `--release <标签>`。

更新命令完成后，等当前任务结束，关闭聊天页并重新打开原启动器。从 0.23.4 升级时，启动器会联网下载剩余文件，完成后打开模型确认页。从 2026.11.28.4 更新约需下载 25 MB。

Windows 双击带 Langlobal logo 的 **Start Agent**，macOS 双击 **setup.command**。已有 Windows 旧安装升级后先打开一次原启动器，安装目录会出现 **Start Agent**。每次启动在浏览器确认对话模型，默认是 DeepSeek Flash。Windows 和 macOS 的安装目录会随更新同步 `使用说明.html`。启动页和 Langlobal Agent 聊天页默认使用简体中文，均可切换英文。

美术和销售版用户可在网页的「设置 → 工具与密钥 → Embedding」修改知识库 API 地址和 Key。

PM 版内置 LQA 表格校验和 LQA 日报同步。项目配置和工作资料由有权限的同事在本机提供。

上游 Webapp 由 Nous Research 开发，使用 [MIT 许可证](LICENSE.hermes)。
