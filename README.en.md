<p align="center">
  <img src="webui/assets/logo-github.png" alt="MaoMao Course Helper Logo" width="128" height="128">
</p>

<h1 align="center">MaoMao Course Helper v2.4.0</h1>

<p align="center">Multi-module learning automation assistant · ZJY / Ulearning</p>

<p align="center">
  <a href="README.md">简体中文</a> · <a href="README.en.md"><strong>English</strong></a>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.14-3776AB?style=flat&logo=python&logoColor=white">
  <img alt="JavaScript" src="https://img.shields.io/badge/JavaScript-ES6%2B-F7DF1E?style=flat&logo=javascript&logoColor=black">
  <img alt="HTML5" src="https://img.shields.io/badge/HTML-5-E34F26?style=flat&logo=html5&logoColor=white">
  <img alt="CSS3" src="https://img.shields.io/badge/CSS-3-1572B6?style=flat&logo=css3&logoColor=white">
  <img alt="PowerShell" src="https://img.shields.io/badge/PowerShell-5.1-5391FE?style=flat&logo=powershell&logoColor=white">
  <img alt="Batchfile" src="https://img.shields.io/badge/Batchfile-Windows-4D4D4D?style=flat&logo=windows&logoColor=white">
</p>

<p align="center">
  <img alt="Windows" src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D4?style=flat&logo=windows&logoColor=white">
  <img alt="WebView2" src="https://img.shields.io/badge/UI-WebView2-5E5CE6?style=flat&logo=microsoftedge&logoColor=white">
  <img alt="Playwright" src="https://img.shields.io/badge/Automation-Playwright-2EAD33?style=flat&logo=playwright&logoColor=white">
  <img alt="PyInstaller" src="https://img.shields.io/badge/Package-PyInstaller-FF6B35?style=flat">
  <img alt="Version" src="https://img.shields.io/badge/Version-v2.4.0-2F5FE0?style=flat">
</p>

<p align="center">
  <a href="https://github.com/MuHuaZiCOD/maomao-course-helper/releases/latest"><strong>Download latest release</strong></a>
</p>

A portable Windows 10 / 11 app. It drives your local Microsoft Edge browser to automate courseware learning on ZJY (智慧职教) and Ulearning (优学院).

---

## 1. How to Use

1. Download `MaoMaoHelper-v2.4.0-win64.zip`.
2. Extract it to any folder. Avoid Chinese characters and spaces in the path.
3. Double-click `猫猫网课助手.exe`.
4. On first launch, the Software Notice / Disclaimer appears:
   - Read for 5 seconds;
   - Tick "I have read and agree";
   - Click "Agree and enter";
   - The update notice for the current version opens next. Click "Got it" to close it;
   - After each software update, the first launch shows the update notice again;
   - The disclaimer is shown only once on first use.
5. Choose "智慧职教" or "优学院" at the top and sign in first.
6. Return to Overview and click "Launch browser".
7. Select a course / chapter / courseware in the opened browser; automation takes over.
8. Click "Stop" or close the window to stop.

### Window Controls

- Drag the top title bar to move the window;
- Top-right buttons: minimize, maximize / restore, close;
- Double-click the title bar to maximize or restore;
- Closing the window also stops the automation task.

### Theme and Motion

- Entry: gear menu (top right) → "Theme & Appearance";
- Five motion levels: None / Low / Medium / High / Full;
- Component feedback scales with the level: switch slider transitions, button press spring;
- Switching dark / light mode expands the color from the button across the page;
- Status pill text and title-bar module names fade on change; repeated toasts replay a slide-up;
- Choose "None" to disable all animations for low-spec PCs or remote desktops.

### ZJY (智慧职教)

- Open "Account" on the bottom dock;
- Click "Open ZJY Login";
- Complete sign-in in the SSO window;
- Return to Overview and launch the browser.

### After Finishing a Chapter (Auto Next Module)

- When the footer shows "No next courseware", the app returns to the course home page and automatically picks the first unfinished module and courseware by the on-page "Learned: x%" progress;
- Modules and sections are expanded automatically; quizzes, tests, exams, homework, discussions and surveys are skipped and never completed automatically;
- When all modules are 100% or only quizzes remain, the app waits quietly for a manual choice without popups or sounds;
- Add `--no-auto-module` to the script to disable auto selection.

### Ulearning (优学院)

- Open "Account" on the bottom dock;
- Enter your Ulearning username and password and click "Save account";
- Return to Overview and launch the browser; Ulearning opens and signs in automatically;
- Credentials are stored locally in `data/ulearning_credentials.json` and never uploaded.

### Ulearning Automation Flow

- Automatically clicks "Got it / Skip all prompts";
- After you select a course, waits 2 seconds, handles prompts and opens "Courseware";
- After you select a learning topic, a new tab plays videos automatically;
- Moves to the next video once "Watched / Completed" appears;
- On exercise pages clicks "Next page → Leave → Continue to next chapter";
- After all topics are complete, closes the UA learning tab and keeps the course page.

> If Windows shows "Windows protected your PC", click "More info" → "Run anyway".
>
> Requires WebView2 Runtime (usually bundled with Windows 10/11) and local Edge.

---

## 2. Extensions

Entry: gear menu (top right) → "Extensions". The window has two entries: "Browser Extensions" and "AI Extensions". Switching uses an irregular wave-shaped circular reveal.

### Browser Extensions

- Click "Install ZIP extension" and choose a ZIP containing `manifest.json`; it is extracted and installed automatically;
- Each extension has separate "智慧职教" and "优学院" switches, enabled per module;
- Built-in SpeedPilot lives in `_internal/extensions/speedpilot-extension/`; it can be disabled but not deleted;
- Manually installed extensions live in `data/extensions/`; enabled state is in `data/extensions.json`.

### AI Extensions

- Activation: click "AI Extensions" — the button is gray and shows "Click to enter key" until activated; clicking opens the key window; after a valid key, the button becomes available;
- The list reads `*.json` extension files from `data/AI_Extensions/`;
- "Add extension" creates a new extension (default name "Custom model") and adds it to the list;
- Click an entry to edit: name, API base, API key, model and reasoning effort (Low / Medium / High); "Remove model" next to "Save" deletes it;
- Mainstream providers are recognized automatically by API domain; when recognized, the entry name and icon switch to the provider and the name is locked; otherwise a custom name can be used;
- Extension format is documented in `AI_Extensions/README.md`; `AI_Extensions/custom-model.json` is an example — copy it to `data/AI_Extensions/` to see it in the UI;
- Recognized providers: OpenAI, Anthropic Claude, Google Gemini, DeepSeek, Qwen, Kimi (Moonshot), Zhipu GLM, Doubao / Volcengine Ark, Tencent Hunyuan, Baidu ERNIE, iFlytek Spark, MiniMax, SiliconFlow, OpenRouter, Azure OpenAI, Groq, xAI, Mistral, Ollama (local).

## 3. Check for Updates

The app checks GitHub for the latest version on startup, or click "Check for updates" in gear menu → "Update Notice".

- Click "Download and install" after a new version is found; the app downloads the matching release ZIP, replaces program files and restarts automatically;
- Updates replace program files only; the `data/` folder (login state, settings, extensions) is kept;
- Automatic updates work for packaged builds only; source runs are told to use the release package;
- If download fails, download manually from Releases and extract over the folder;
- Update log: `%TEMP%/maomao-update.log`.

---

## 4. FAQ

**Launch button is gray?**

- ZJY requires SSO login first;
- Ulearning requires saved credentials first;
- Check each module after switching.

**SmartScreen warning?**

Click "More info" → "Run anyway".

**Missing WebView2?**

Install Microsoft Edge WebView2 Runtime.

**Disclaimer appears on every launch?**

It should appear only on first use; acceptance is saved in `data/disclaimer.json`. Deleting that file shows it again; if it still repeats, make sure `data/` is writable.

**Ulearning asks for credentials again?**

Make sure `data/ulearning_credentials.json` exists; after clearing credentials, save them again.

**Ulearning does not play automatically?**

Make sure a learning topic is selected and `ua.ulearning.cn/learnCourse/learnCourse.html` is open.

**Video does not advance after finishing?**

Wait for "Watched / Completed"; if the page layout changed, refresh the page or restart the task.

**Learning tabs stay open after all topics finish?**

The app closes the `ua.ulearning.cn` learning tab and keeps the `courseweb.ulearning.cn` course page.

**Folder cannot be deleted after closing the app?**

Make sure the window is fully closed; an old `msedgewebview2` process may hold files for a few seconds. Wait or end it, then delete.

**Where are account and learning data stored?**

Locally in `data/`; nothing is uploaded to a server.

**Update check fails?**

Make sure GitHub is reachable, or download manually from Releases. Auto-update supports packaged builds only.

**Will updates delete accounts or settings?**

No. Updates replace program files only; `data/` is preserved.

---

## 5. Development and Build

### Run from Source

```powershell
python -m pip install -r requirements.txt
python gui_app.py
```

### Version

`APP_VERSION` in `gui_app.py` is the single source of truth and syncs WebUI, README and the user manual:

```powershell
python sync_version.py            # verify
python sync_version.py --set 2.3.1
python sync_version.py --write
```

### Packaging

```powershell
./build_portable.ps1              # writes dist/MaoMaoHelper-v<version>-win64.zip
./build_portable.ps1 -CheckOnly   # check Python and version consistency only
./build_portable.ps1 -NoZip       # unpacked directory only
```

### Tests

```powershell
python tests/test_fixture.py
```

### App Icon

The icon is generated from `webui/assets/logo.png`:

```powershell
python icon_tool.py            # generates webui/assets/app.ico
```

The build script runs this step and embeds the icon into the EXE. At runtime a fresh `data/app-icon.ico` is generated from the current logo, so replacing the logo updates the window icon too.

### Project Structure

```text
gui_app.py              WebUI backend and update logic
zjy_auto_next.py        Playwright automation core
webui/                  Frontend pages and assets
extensions/             Built-in SpeedPilot extension
tests/                  Local offline regression tests
sync_version.py         Version sync / verification
icon_tool.py            Generates multi-size app.ico from the logo
AI_Extensions/          Workspace AI extension examples and format docs
license_core.py         AI extension key verification (bundled)
keygen_gui.py           Key generator GUI (developer-only)
build_keygen.ps1        Builds the standalone key generator EXE
build_portable.ps1      PyInstaller packaging script
requirements*.txt       Python dependencies
```

---

## 6. Disclaimer

Full text is shown on first launch and stored in `webui/disclaimer.txt`.

- This software is for personal learning and research only;
- Commercial or illegal use is strictly prohibited;
- You are responsible for any consequences of use;
- Follow your school's course requirements and platform rules.
