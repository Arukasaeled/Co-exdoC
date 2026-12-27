<p align="center"><img src="docs/logo.png" width="96" alt="Co-exdoC mirror icon"></p>

<h1 align="center">Co-exdoC</h1>

<p align="center"><strong>Run independent Codex desktop profiles side by side on Windows.</strong></p>
<p align="center"><a href="README.md">简体中文</a> · English</p>

Keep a coding session open with one provider while a second window reviews changes with another. Co-exdoC launches the installed Codex desktop app with a separate configuration, API key, model catalog and local conversation history for each profile.

![Co-exdoC running on Windows in dark mode](docs/screenshots/dark.png)

*Captured on Windows. Profile names, provider domains and process IDs are masked. The app interface is in Simplified Chinese.*

## Quick start

Install the Microsoft Store version of Codex (`OpenAI.Codex`) and Python with **Tk 9**. The UI uses Tk 9's SVG support. Tested with Python 3.14.7 and Tk 9.0.4. Run these commands in PowerShell and check that the Tk version starts with 9.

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
| [![Light theme](docs/screenshots/light.png)](docs/screenshots/light.png) | [![Empty profile form](docs/screenshots/new-profile.png)](docs/screenshots/new-profile.png) |

## Using the launcher

- **新建实例** (`Ctrl+N`) creates a profile. Enter a name, HTTPS base URL and API key. Pick a supported model and click **启动直连** to launch.
- **复制** duplicates the provider settings and starts with an empty conversation history. **编辑** changes settings for the next full launch. Save with `Ctrl+Enter`.
- **读取会话链接** previews user messages and final answers from a local thread link. Select the text you want to transfer. No automatic sharing or history merging occurs.
- **全部启动** staggers launches. **全部关闭** requests a normal quit for all running managed profiles, including hidden search results. You have three seconds to cancel. Save your work first.
- Search with `Ctrl+K`, refresh with `F5`, or drag the window shade to change themes with the mouse. `Ctrl+T` also toggles the theme.
- **从 CC Switch 导入** is an optional read-only import. Existing local records are preserved. Neither CC Switch nor the default Codex window needs to stay open.

## Scope and privacy

Codex sends model requests to your configured HTTPS endpoint. The launcher does not operate a forwarding server, aggregate providers or fail over. System proxies, VPNs and upstream services can still affect the connection. Your provider must support the Responses API, independent API keys and the selected model. Reasoning levels depend on provider support.

Profiles have separate Codex, SQLite and Electron data directories. They share Windows user permissions and filesystem access. Work in separate directories to avoid conflicting edits. Continuing an existing thread after changing the endpoint may send its history to the new provider.

Local data stays under `%USERPROFILE%\.codex-direct` for compatibility. Windows DPAPI protects the stored profile records for the current user. Keys and extra headers are passed through the child process environment. Keep databases, process environments, logs and private conversations out of bug reports.

This is an independent community project with no OpenAI affiliation. Desktop updates may affect profile isolation, menu automation or local history formats. Verify the chosen profile and model after updating. A normal quit may require confirmation in the desktop app.

## Credits

Based in part on [InstanceDeck](https://github.com/tanzir71/instancedeck), [AI Multi-Instance](https://github.com/Zoltak-Dev/ai-multi-instance) and [Codex Deck](https://github.com/Kingsman-Key/codex-deck). Interaction references include [LeiBox](https://leibox.pantoria.cn/). See [third-party notices](THIRD_PARTY.txt) for attribution and licenses.
