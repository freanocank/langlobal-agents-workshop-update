# Langlobal Agents Workshop 更新

[完整基础包](https://github.com/freanocank/langlobal-agents-workshop-update/releases/tag/workshop-2026.11.27.1) · [下载图文使用说明](https://github.com/freanocank/langlobal-agents-workshop-update/releases/download/workshop-2026.11.27.1/workshop-guide.html) · [Latest 增量更新](https://github.com/freanocank/langlobal-agents-workshop-update/releases/latest)

- 首次安装或需要恢复时，选择自己部门和系统的 `-full.zip`。项目管理、美术、资源和销售均提供 Windows x64 与 Apple Silicon Mac 基础包。完整包带有 Hermes、Python、Webapp 和部门通用技能。知识库和项目专属资料可在本机配置。
- 已有 Hermes 0.23.4 便携版时，可运行更新器直接从 GitHub 原地升级。更新器按本机安装身份选择资产并校验 SHA-256。现有配置、会话和工作资料留在安装目录的 `data/`。

已经有更新器的包可用包内 Python 运行 `scripts/workshop_update.py --root <安装目录>`。首次接入用本仓的 `workshop_update.py`。默认拉取 Latest，验收时传管理员提供的 `--release <标签>`。

更新后重新打开原启动器，在浏览器确认 DeepSeek Flash 配置。Windows 和 macOS 的安装目录会随更新同步 `使用说明.html`。旧更新器首次升级时，说明会在重开原启动器时自动写入。启动页和 Hermes 聊天页默认使用简体中文，均可切换英文。

Hermes Webapp 由 Nous Research 开发，使用 [MIT 许可证](LICENSE.hermes)。
