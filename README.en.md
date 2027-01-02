<p align="center"><a href="https://github.com/Arukasaeled/Co-exdoC/releases/download/v0.4.0/Co-exdoC-flow.mp4"><img src="docs/screenshots/prism-flow.webp" width="920" alt="Six-second preview of the Co-exdoC desktop with blue highlights moving around the painted rim"></a></p>

<h1 align="center">Co-exdoC</h1>

<p align="center"><strong>Run independent Codex desktop profiles side by side on Windows.</strong></p>
<p align="center"><a href="https://github.com/Arukasaeled/Co-exdoC/releases/latest/download/Co-exdoC-Windows-x64.exe"><strong>Download for Windows x64</strong></a> · <a href="https://github.com/Arukasaeled/Co-exdoC/releases/latest">Release notes</a> · <a href="https://github.com/Arukasaeled/Co-exdoC/releases/download/v0.4.0/Co-exdoC-flow.mp4">Original video · 6 seconds</a> · <a href="README.md">简体中文</a></p>

Use one installation of Codex to run several desktop profiles at once. A profile can hold multiple API keys. Each key opens a separate window with its own conversations, so you can write code in one window and review it in another. The preview uses sample data.

## Quick start

Install the Microsoft Store version of Codex and open it once. Download [Co-exdoC-Windows-x64.exe](https://github.com/Arukasaeled/Co-exdoC/releases/latest/download/Co-exdoC-Windows-x64.exe) and double-click it. Choose **新建实例** to create a profile or **从 CC Switch 导入** to import one. No separate Python installation, Git or CC Switch is required.

The executable is unsigned. Windows may display an unknown publisher warning. Check the repository and release details before running it. To update, close the launcher and replace the EXE. Your profiles and conversations live outside the program directory.

### Run from source (optional)

Install the Microsoft Store version of Codex (`OpenAI.Codex`) and Python with **Tk 9**. The UI uses Tk 9 for SVGs and Windows Direct3D 11 for the shell, with WARP as the software fallback. Tested with Python 3.14.7 and Tk 9.0.4. Run these commands in PowerShell and check that the Tk version starts with 9.

```powershell
git clone https://github.com/Arukasaeled/Co-exdoC.git
py -3.14 -c "import tkinter as t; print(t.TkVersion)"
cd Co-exdoC
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\Co-exdoC.cmd
```

Alternatively, extract the [ZIP archive](https://github.com/Arukasaeled/Co-exdoC/archive/refs/heads/main.zip) and create the virtual environment in the extracted directory. Double-click `Co-exdoC.cmd` on subsequent launches.

| Light theme | New profile |
| --- | --- |
| [![Light theme](docs/screenshots/prism-light.png)](docs/screenshots/prism-light.png) | [![Connection settings and launch preview](docs/screenshots/prism-create.png)](docs/screenshots/prism-create.png) |

## Run two keys in one profile

Launch an existing profile, then click **多 Key → 新增 Key** beside the API key field. Enter an alias and a different key, click **保存并选用** to save and select it, then click **启动直连**. The first window stays open. Select a row in the panel to focus or close just that window.

![Key panel with sample aliases, two running windows and one stopped key](docs/screenshots/prism-keys.png)

Keys share the endpoint, extra headers and model settings. The primary key keeps the original conversations. Each additional key has a separate Codex home, SQLite database and Electron directory. The launcher selects the primary key again when it restarts. Use v0.5.0 or later for profiles with multiple keys.

## Using the launcher

- Scroll over the left-side instance dial or click an adjacent slot to load its settings. Instance and model lists glide to a stop after a wheel burst. With focus on the workbench background, use the arrow keys to switch profiles and Enter to launch or focus. The **+** on the lower bezel creates a new profile.
- Drag the rim or title to move the window. Drag the lower-right edge of the upper screen to resize it. Transparent areas pass clicks through to the desktop. The lens follows the pointer even outside the window. Turn off pointer lighting to disable this tracking. Minimizing the window pauses rendering. The launcher respects the Windows animation setting.
- Scroll the profile overview and model list with the wheel or a precision touchpad. Scrolling slows to a stop on a whole row. Reverse direction to change course immediately or click to stop.
- **新建实例** (`Ctrl+N`) creates a profile. Enter a name, HTTPS base URL and API key. Click **获取模型** to request the model list using the key and any extra headers. Search and select models in the library on the right. Click a star or press `Ctrl+D` in the list to set the default. You can also type a model ID manually. Click **创建实例** to save and **启动直连** to launch.
- **更多 → 复制为新实例** copies the provider settings and only the selected key into a new profile with an empty conversation history. **编辑** changes settings for the next full launch. Save with `Ctrl+Enter`.
- **会话预览** shows local questions and answers in groups of up to five turns. Older messages with no phase are labeled and may include progress updates. Select the text you want to transfer. No automatic sharing or history merging occurs.
- **批量启动** starts the selected key of each profile in scope. **批量关闭** covers all running keys of those profiles. Check the window count before confirming. You have three seconds to undo a batch quit.
- Use F6 for the keyboard list, arrow keys to select a row and Shift+F10 for more actions. Archive a stopped profile from **更多** and restore it from **归档**.
- Search with `Ctrl+K`, refresh with `F5`, or drag the shade on the [search screen](docs/screenshots/prism-search.png) to change themes with the mouse. `Ctrl+T` also toggles the theme.
- **从 CC Switch 导入** is an optional read-only import. Existing local records are preserved. Neither CC Switch nor the default Codex window needs to stay open.

## Model and profile settings

Click a checkbox to include a model. Click its name to edit the display name, context size, input types, Fast menu visibility and reasoning levels. Select **设为默认** to use it at launch. Switch models without losing drafts, then save everything at once.

| Model settings | Profile defaults |
| --- | --- |
| [![Individual model overrides](docs/screenshots/prism-model.png)](docs/screenshots/prism-model.png) | [![Profile defaults and transport settings](docs/screenshots/prism-options.png)](docs/screenshots/prism-options.png) |

An explicit model window overrides the profile window. Leave both blank to inherit the client template. Keep the auto-compaction threshold below the smallest active context window. The profile also controls web search, verbosity, WebSocket support, stream idle timeouts and retries. Retries stay with the same provider. Showing Fast in the menu does not activate it. Using it may incur additional charges.

Use **Ctrl+1 / 2 / 3** in the editor to switch sections. A **待重启** badge means the running profile needs a full quit and relaunch to apply edits.

## Scope and privacy

Codex sends model requests to your configured HTTPS endpoint. The launcher does not operate a forwarding server, aggregate providers or fail over. System proxies, VPNs and upstream services can still affect the connection. Your provider must support the Responses API, independent API keys and the selected model. Models without a matching local template use a generic text profile. A listing does not guarantee Responses API compatibility or reasoning support.

Profiles have separate Codex, SQLite and Electron data directories. They share Windows user permissions and filesystem access. Work in separate directories to avoid conflicting edits. Continuing an existing thread after changing the endpoint may send its history to the new provider.

Local data stays under `%USERPROFILE%\.codex-direct` for compatibility. Windows DPAPI protects the stored profile records for the current user. Keys and extra headers are passed through the child process environment. Keep databases, process environments, logs and private conversations out of bug reports.

This is an independent community project with no OpenAI affiliation. Desktop updates may affect profile isolation, menu automation or local history formats. Verify the chosen profile and model after updating. A normal quit may require confirmation in the desktop app.

## Credits

Based in part on [InstanceDeck](https://github.com/tanzir71/instancedeck), [AI Multi-Instance](https://github.com/Zoltak-Dev/ai-multi-instance) and [Codex Deck](https://github.com/Kingsman-Key/codex-deck). Interaction references include [LeiBox](https://leibox.pantoria.cn/). See [third-party notices](THIRD_PARTY.txt) for attribution and licenses.
