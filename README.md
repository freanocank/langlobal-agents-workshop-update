# Langlobal Agents Workshop 更新

Windows 和 macOS 便携版从 GitHub Releases 下载更新。更新器读取本机安装包身份，按部门和系统选择版本，下载后校验 SHA-256。现有配置、会话、知识库和其他工作数据保存在本机安装目录的 `data/` 中。

正式更新使用 Releases 中标记为 Latest 的版本。试用更新时，由管理员提供具体 Release 标签。

已经有更新器的安装包可用包内 Python 运行 `scripts/workshop_update.py`。首次接入时使用本仓的 `workshop_update.py` 并传入 `--root` 指向现有安装目录。

首次浏览器升级适用于带 Hermes 0.23.4 的 Workshop 便携包，升级后重新打开原来的启动器确认 DeepSeek Flash 配置。

Hermes Webapp 由 Nous Research 开发，使用 [MIT 许可证](LICENSE.hermes)。
