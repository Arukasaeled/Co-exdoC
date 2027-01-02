<p align="center"><a href="https://github.com/Arukasaeled/Co-exdoC/releases/download/v0.4.0/Co-exdoC-flow.mp4"><img src="docs/screenshots/prism-flow.webp" width="920" alt="Co-exdoC 工作台 6 秒预览，蓝青流光沿机身边缘起伏"></a></p>

<h1 align="center">Co-exdoC</h1>

<p align="center"><strong>在 Windows 上并排运行多个 Codex 桌面实例</strong></p>
<p align="center"><a href="https://github.com/Arukasaeled/Co-exdoC/releases/latest/download/Co-exdoC-Windows-x64.exe"><strong>下载 Windows x64 免安装版</strong></a> · <a href="https://github.com/Arukasaeled/Co-exdoC/releases/latest">版本说明</a> · <a href="https://github.com/Arukasaeled/Co-exdoC/releases/download/v0.4.0/Co-exdoC-flow.mp4">原版视频 · 6 秒</a> · <a href="使用说明.md">使用说明</a> · <a href="README.en.md">English</a></p>

只需安装一份官方 Codex 桌面版。一个实例可保存多个 API Key，每个 Key 都能单独启动、切回和关闭。用主 Key 写代码，再用「代码审查」打开另一个窗口，两边共用模型设置，各自保留会话。

## 从一个窗口开始

1. 点左侧星盘的 **新建实例** 或直接在空白工作台填写名称、HTTPS Base URL 和 API Key，点 **获取模型**。在右侧模型库搜索、勾选模型，点星标指定默认模型，再点 **创建实例**。
2. 点击 **启动直连**。首次运行可能需要完成桌面版的引导。原版主窗口可以保持关闭。
3. 同一接口下用不同密钥时，点 **多 Key → 新增 Key**。需要另一套接口或模型设置时，点 **更多 → 复制为新实例**，副本只带入当前选中的密钥。
4. 想让另一个实例了解之前的讨论，复制原会话的深度链接，在 **会话预览** 中预览并选取要带过去的文字。

*顶部动图使用示例数据。关闭 Windows「动画效果」后，应用会停用持续动画。也可以查看[浅色主题](docs/screenshots/prism-light.png)。*

| 深色主题 | 新建实例 |
| --- | --- |
| [![深色主题实机截图](docs/screenshots/prism-dark.png)](docs/screenshots/prism-dark.png) | [![连接设置与启动路径预览](docs/screenshots/prism-create.png)](docs/screenshots/prism-create.png) |

## 同一个实例同时开两个 Key

先启动已有实例，点 API Key 旁的 **多 Key**，填写新 Key 的别名和密钥，点 **保存并选用 → 启动直连**。主 Key 的窗口会继续运行。再次打开面板，选中任意一行即可切回或关闭对应窗口。

![多 Key 面板，示例中的主 Key 和代码审查正在运行，文档尚未启动](docs/screenshots/prism-keys.png)

顶栏显示当前选中的 Key。各 Key 共用接口、额外请求头和模型参数。旧实例的主 Key 沿用原会话目录。管理器重新打开时默认选中主 Key。详见[多 Key 操作与升级提示](使用说明.md#多-key-模式)。

## 按模型调参数

点击右侧模型库的模型名称即可编辑。你可以给一个模型设 192k 上下文和高推理强度，让其他模型沿用实例的 128k 默认窗口。切换模型时会保留草稿。点「设为默认」选择启动模型，完成后一起保存。

| 模型参数 | 实例选项 |
| --- | --- |
| [![设置模型显示名、上下文、输入能力、Fast 和推理档位](docs/screenshots/prism-model.png)](docs/screenshots/prism-model.png) | [![设置自动压缩、联网搜索、回答详略、传输与重试](docs/screenshots/prism-options.png)](docs/screenshots/prism-options.png) |

模型设置优先于实例默认值。Fast 仅控制菜单入口，启用后可能产生额外费用。所有能力以供应商实际支持为准。详见[参数说明](使用说明.md#调整模型与实例参数)。

## 安装与启动

**推荐使用免安装版。** 先安装 Microsoft Store 版 Codex 并打开一次。下载 [Co-exdoC-Windows-x64.exe](https://github.com/Arukasaeled/Co-exdoC/releases/latest/download/Co-exdoC-Windows-x64.exe)，双击后点「新建实例」或「从 CC Switch 导入」。无需安装 Python、Git 或 CC Switch。

此版本未做代码签名，Windows 可能提示发布者未知。请核对仓库地址和 Release 页面中的文件信息。升级时退出管理器，用新版 EXE 替换旧文件即可，本机配置与会话存放在程序目录之外。

### 从源码运行（可选）

需要 Windows、已安装的 Microsoft Store 版 Codex（包名 `OpenAI.Codex`），以及带 **Tk 9** 的 Python。界面使用 Tk 9 的 SVG 支持和 Windows 自带的 Direct3D 11。硬件设备不可用时改用 WARP 软件渲染。本机验证环境为 Python 3.14.7 和 Tk 9.0.4。使用 PowerShell 运行以下命令，先确认第二行输出的 Tk 版本为 9.x。

```powershell
git clone https://github.com/Arukasaeled/Co-exdoC.git
py -3.14 -c "import tkinter as t; print(t.TkVersion)"
cd Co-exdoC
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\Co-exdoC.cmd
```

也可以直接下载 [项目 ZIP](https://github.com/Arukasaeled/Co-exdoC/archive/refs/heads/main.zip)，解压后在项目目录创建虚拟环境并安装依赖。之后双击 `Co-exdoC.cmd` 即可。

### 本地构建

使用 Windows x64、Python 3.14.7 和 Tk 9，在虚拟环境内执行以下命令。生成的 EXE 位于 `dist/windows/`。构建时会预编译 Direct3D 11 着色器，并核对图标、轮廓纹理、启动配方、退出助手、着色器和许可文件。

```powershell
python -m pip install -r requirements-build.txt
python -m unittest discover -s tests
python build_windows.py
```

## 日常操作

| 操作 | 用法 |
| --- | --- |
| 切换实例 | 在机身左侧星盘上滚动，或点击相邻槽位。焦点位于工作台空白处时，用方向键切换，按 `Enter` 启动或切窗 |
| 搜索与筛选 | 按 `Ctrl+K` 搜索实例名、模型或域名，按运行状态筛选。两份列表都支持惯性滚动，反向滚动立即换向，点击即可停住。[查看实例管理页](docs/screenshots/prism-search.png) |
| 新建与编辑 | `Ctrl+N` 新建，`Ctrl+Enter` 保存。运行中的实例完全退出并重新启动后会应用新配置 |
| 批量管理 | 批量启动按每个实例当前选中的 Key 执行。批量关闭覆盖所选实例下全部运行窗口，3 秒内可跨页撤销 |
| 切换主题 | 点顶栏日月图标、按 `Ctrl+T` 或拖动搜索页的舷窗。下次启动沿用上次选择 |
| 可选导入 | 只读导入 CC Switch 中兼容的 Codex 卡片，保留已有的本地编辑。日常运行无需打开 CC Switch |

## 连接与数据边界

- **模型请求**由 Codex 发往所选供应商的 HTTPS 接口。Co-exdoC 不运行本地转发服务，也不做聚合或故障转移。系统代理、VPN 和供应商自己的上游仍可能影响网络路径。
- **供应商兼容性**要求原生支持 Responses API 和独立密钥。点击「获取模型」才会携带密钥和额外请求头访问供应商的模型列表。也可以手填模型 ID。本机没有模板的模型按通用文本模型处理。菜单显示的推理档位（包括 Persistent）仍需供应商实际支持。
- **实例目录**通过 `CODEX_HOME`、`CODEX_SQLITE_HOME`、`CODEX_ELECTRON_USER_DATA_PATH` 和 `--user-data-dir` 分开。实例共享 Windows 用户权限和电脑上的项目文件，建议不同开发任务使用不同工作目录。
- **配置存储**沿用 `%USERPROFILE%\.codex-direct`，旧版用户无需迁移。配置数据由 Windows 当前用户的 DPAPI 加密，密钥和额外请求头通过子进程环境交给 Codex。请勿分享数据库、进程环境、日志或未脱敏截图。
- **会话预览**只读查找本机的提问和答复。旧格式未标明阶段的消息会单独标注，不会自动向其他供应商发送内容。若在原实例上更换供应商，继续旧对话时历史内容可能随请求发送。

## 使用提示

Co-exdoC 是独立的社区项目，与 OpenAI 无隶属关系。官方客户端更新可能改变启动参数、菜单和数据库格式。更新后请先检查实例和模型是否匹配。关闭功能调用客户端自己的退出菜单，遇到确认提示需要在相应窗口处理。

更多操作见[详细使用说明](使用说明.md)。反馈问题时请附 Windows、Codex 和 Python 版本，隐藏 API 地址、密钥、自定义名称以及私人会话内容。

## 项目地图

| 位置 | 用途 |
| --- | --- |
| `Co-exdoC.cmd`、`launcher.pyw` | Windows 启动入口。已装依赖时也可运行 `python -B launcher.pyw` |
| `prism/` | Tk 工作台、模型库、搜索与肩键。`keys.py` 管理多个 Key，`window.py` 处理分层窗口与输入，`scene.py` 计算槽位和动效，`scroll.py` 控制惯性，`d3d.py` 加载外壳与电路着色器 |
| `direct.py`、`codex.recipe.json`、`quit-instance.ps1` | 配置、加密、导入、启动配方和进程管理 |
| `draft.py`、`operations.py`、`conversation.py` | 模型草稿、批量队列和本地会话预览 |
| `assets/`、`docs/`、[使用说明](使用说明.md) | 图标、示例截图和操作指南 |
| `tests/` | 在项目根目录执行 `python -m unittest discover -s tests -v` |
| `build_windows.py`、`dist/windows/` | 安装构建依赖后运行 `python build_windows.py`，生成 `Co-exdoC-Windows-x64.exe` |

## 致谢

启动配方来自 [InstanceDeck](https://github.com/tanzir71/instancedeck)，进程启动和导入逻辑参考并改编自 [AI Multi-Instance](https://github.com/Zoltak-Dev/ai-multi-instance) 与 [Codex Deck](https://github.com/Kingsman-Key/codex-deck)。交互设计参考 [LeiBox](https://leibox.pantoria.cn/)。第三方代码的许可和署名见 [THIRD_PARTY.txt](THIRD_PARTY.txt)。
