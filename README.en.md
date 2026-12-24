<p align="center">
  <img src="webui/assets/logo-github.png" alt="MaoMao Course Helper Logo" width="128" height="128">
</p>

<h1 align="center">MaoMao Course Helper v2.6.0</h1>

<p align="center">Multi-module learning automation assistant · ZJY / Ulearning / Unipus (Legacy)</p>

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
  <img alt="Version" src="https://img.shields.io/badge/Version-v2.6.0-2F5FE0?style=flat">
</p>

<p align="center">
  <a href="https://github.com/MuHuaZiCOD/maomao-course-helper/releases/latest"><strong>Download latest release</strong></a>
</p>

A portable Windows 10 / 11 app. It drives your local Microsoft Edge browser to automate courseware learning on ZJY (智慧职教) and Ulearning (优学院), and supports AI-assisted answering on Unipus (U校园旧版).

---

## 1. How to Use

1. Download `MaoMaoHelper-v2.6.0-win64.zip`.
2. Right-click the ZIP → Properties → tick "Unblock" → Apply, then extract it to any folder (avoid Chinese characters and spaces in the path); if already extracted, run `解除文件锁定.cmd` in the program folder.
3. Double-click `猫猫网课助手.exe`.
4. On first launch, the Software Notice / Disclaimer appears:
   - Read for 5 seconds;
   - Tick "I have read and agree";
   - Click "Agree and enter";
   - The update notice for the current version opens next. Click "Got it" to close it;
   - After each software update, the first launch shows the update notice again;
   - The disclaimer is shown only once on first use.
5. Choose "智慧职教", "优学院" or "U校园（旧版）" at the top and sign in or save credentials first (Unipus and Ulearning auto-answering also need an AI model configured in "AI Extensions").
6. Open "Account" on the bottom dock: after sign-in or saving credentials, the app syncs the personal avatar, name and course cards; click a card to select the course to study.
7. Return to Overview and click "Launch browser". The selected course opens automatically; without a selection you can still pick a course / chapter / courseware manually in the browser.
8. The automation browser is muted by default; click "Stop" or close the window to stop.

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
- Click "Scan to sign in to ZJY"; the app fetches the login QR code silently and shows it in a popup;
- Scan the QR code with WeChat or the "智慧职教+" app; the session is saved, the popup closes and the login process finishes immediately;
- The Account page shows the personal avatar, name, school / class and syncs all courses from the learning space in parallel (usually 1–2 seconds);
- Courses appear as square cards with cover, title, class, host teacher and term; click a card to select the course;
- Return to Overview and launch the browser; the selected course opens automatically and continues with the first unfinished module.

### After Finishing a Chapter (Auto Next Module)

- When the footer shows "No next courseware", the app returns to the course home page and automatically picks the first unfinished module and courseware by the on-page "Learned: x%" progress;
- Modules and sections are expanded automatically; quizzes, tests, exams, homework, discussions and surveys are skipped and never completed automatically;
- When all modules are 100% or only quizzes remain, the app waits quietly for a manual choice without popups or sounds;
- Add `--no-auto-module` to the script to disable auto selection.

### Ulearning (优学院)

- Open "Account" on the bottom dock;
- Enter your Ulearning username and password and click "Save account";
- The "AI answering model" selector on the Account page chooses the model used for automatic quiz answering (shared with Unipus through complete "AI Extensions" configurations); quiz pages cannot be answered automatically until one is configured;
- After saving, the app signs in silently once, reads the personal-center avatar and name, and syncs the course list from `courseweb.ulearning.cn` (course name / teacher / class);
- The "Login run log" card on the Account page shows each sign-in and sync stage with timings in real time; failures show the reason directly. Syncing usually finishes in 3–6 seconds;
- Courses appear as square cards on the Account page; click a card to select the course;
- Credentials are stored locally in `data/ulearning_credentials.json` and never uploaded; avatar and course cache live in `data/ulearning_avatar.img` and `data/ulearning_profile_cache.json`, and the latest sync log is stored in `data/ulearning_sync.log`.

### Ulearning Automation Flow

- Automatically clicks "Got it / Skip all prompts";
- Signs in automatically after launch; with a selected course it opens that course and "Courseware" directly, otherwise it waits for you to pick a course and then opens "Courseware";
- On the Courseware page it detects unfinished topics / chapters (including Start / Continue Study and dropdown entries), enters and completes them one by one, then refreshes the list for the next one;
- Videos play automatically in the learning tab and advance when "Watched / Completed" appears;
- Exercise / quiz pages are answered automatically by the selected AI model (single choice, multiple choice, true/false, fill-in-the-blank, cloze / word bank, sorting, short answer and other types) and submitted before moving to the next page; it only falls back to skipping when no model is configured or answering fails;
- After all unfinished topics are done, closes the learning tab and keeps the course page; topics that cannot be entered automatically are skipped.

### Unipus Legacy (U校园（旧版）)

- Open "Account" on the bottom dock, enter your Unipus username and password in the Unipus card and click "Save account";
- After saving, the app signs in silently at `https://sso.unipus.cn/sso/login` and reads the avatar, name and course list from the student home page `https://u.unipus.cn/user/student`;
- The "AI answering model" selector on the Account page chooses the model used for answering: configure API base, API key and model in gear menu → "Extensions" → "AI Extensions" first; launching stays disabled until a complete model is selected;
- The Account page also includes "Speech synthesis (speaking questions)": speaking questions prefer the original audio from the page injected as microphone input; when original audio is unavailable it falls back to "Local speech" (Windows English system voice, free) or "AI TTS" (OpenAI-compatible /audio/speech endpoint with API base, API key, model and voice); AI failures fall back to local speech automatically;
- Course cards show class, activation status and group (on-campus / self-study); click a card to select the course;
- The "Login run log" card shows sign-in, student home reading, avatar download, browser shutdown and sync results in real time;
- Credentials are stored locally in `data/unipus_credentials.json`; avatar and course cache live in `data/unipus_avatar.img` and `data/unipus_profile_cache.json`; the latest sync log is in `data/unipus_sync.log` and the selected course in `data/unipus_selected_course.json`.

### Unipus Legacy Automation

- After launch it signs in automatically, opens the selected course catalog, clicks "Continue study" to enter the learning page; without a selection you can enter it manually in the browser;
- It walks through top tabs, secondary tasks (such as Reading Out / Getting the Message / Using the Right Word under Exercises) and sidebar nodes, completing every question in order;
- It recognizes single-choice, multiple-choice, fill-in-the-blank, dropdown selection, drag-and-drop word bank, drag matching / ordering and translation / rewriting questions, collects the section's courseware text and images (articles, reading materials, question pictures) and sends them to the selected AI extension model; multimodal API models can read images directly, while the API falls back to text-only courseware when images are unsupported;
- Speaking questions (such as vocabulary cards under Words and Expressions) prefer the original audio from the page (word card audio / oral question audio), injected as the browser microphone input, and let the page's native recording and scoring flow complete the answer; when original audio is unavailable it falls back to local / AI speech synthesis; scores below 70 are re-answered automatically (up to 3 attempts);
- It clicks "Submit / Submit answers / Next question", handles confirmation dialogs and moves to the next question or the next tutorial tab / sidebar node;
- Supports dropdown selection and mouse drag-and-drop questions (word bank fill-in, drag matching / ordering); automation uses human-like pacing and detects platform rate-limit notices ("too frequent / try again later / rate limited") to pause and retry automatically;
- AI calls support OpenAI-compatible APIs, Anthropic and Gemini; you can switch models in "AI Extensions" at any time.

> If Windows shows "Windows protected your PC", click "More info" → "Run anyway"; if Smart App Control blocks it, see the FAQ below or the pinned "问题解决" GitHub Issue.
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
- Recognized providers: OpenAI, Anthropic Claude, Google Gemini, DeepSeek, Qwen, Kimi (Moonshot), Zhipu GLM, Doubao / Volcengine Ark, Tencent Hunyuan, Baidu ERNIE, iFlytek Spark, MiniMax, SiliconFlow, OpenRouter, Azure OpenAI, Groq, xAI, Mistral, Ollama (local);
- The Unipus and Ulearning "AI answering model" selectors read these complete configurations (API base, API key and model are all required before a model is ready); the state API never returns the API key;
- Clicking "Add extension" first opens a model picker grouped into Domestic / Global with search; choosing a model prefills the API base and default model, and the API base stays editable in the editor with automatic provider detection by domain;
- The "Auto-detect (model)" button next to the model field uses the current API base and API key to read the available model list; click a detected model to fill it in;
- "Prompt injection" is supported: the default is "仅需给我提供题目和答案即可，不需要有任何与题目无关的词语出现在输出里" and it is appended to the answering system prompt; leave it empty to disable injection;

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
- Unipus requires saved credentials and a complete AI answering model first;
- Check each module after switching.

**Windows protected your PC (SmartScreen)?**

Click "More info" → "Run anyway". The app is a portable unsigned build, so SmartScreen may show this warning on first launch; you can also right-click the ZIP → Properties → tick "Unblock" before extracting to avoid blocked files.

**Files blocked by Windows / "This file has been blocked"?**

A browser-downloaded ZIP may carry the Windows Mark of the Web, which extracted exe / dll files inherit. Prefer right-clicking the ZIP → Properties → tick "Unblock" → Apply before extracting. If already extracted, run `解除文件锁定.cmd` in the program folder, or run `Get-ChildItem -Recurse -File | Unblock-File` in PowerShell there. The app also clears this mark from its own folder at startup and during auto-updates.

**Blocked by Windows 11 Smart App Control?**

Smart App Control does not allow per-app exceptions: unsigned apps or apps without enough cloud trust are blocked. Wait for a signed build, or manually turn off Smart App Control in Windows Security → App & browser control → Smart App Control (whether it can be re-enabled depends on the Windows build; evaluate the risk yourself). Managed school / enterprise devices may be restricted by policy and require an administrator. See the pinned "问题解决" GitHub Issue for details.

**Missing WebView2?**

Install Microsoft Edge WebView2 Runtime.

**Disclaimer appears on every launch?**

It should appear only on first use; acceptance is saved in `data/disclaimer.json`. Deleting that file shows it again; if it still repeats, make sure `data/` is writable.

**Ulearning asks for credentials again?**

Make sure `data/ulearning_credentials.json` exists; after clearing credentials, save them again.

**Ulearning does not play automatically?**

Make sure credentials are saved and course cards are synced. With a selected course the app opens "Courseware" and enters unfinished topics automatically; without a selection, pick a course in the browser first. Topics that cannot be entered automatically are skipped while the app continues with the others.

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

#### Code Signing and Verification

The default build is unsigned. With a trusted code-signing certificate, the script signs `猫猫网课助手.exe` and verifies the signature:

```powershell
# Certificate already installed in CurrentUser / LocalMachine store
$env:MAOMAO_SIGN_THUMBPRINT = "certificate thumbprint"
./build_portable.ps1

# Or a PFX file (password is read from an environment variable only)
$env:MAOMAO_SIGN_PFX = "C:\\path\\codesign.pfx"
$env:MAOMAO_SIGN_PFX_PASSWORD = "certificate password"
./build_portable.ps1

# Optional: timestamp server (default http://timestamp.digicert.com) and required signing
$env:MAOMAO_SIGN_TIMESTAMP_URL = "http://timestamp.digicert.com"
$env:MAOMAO_REQUIRE_SIGN = "1"
```

The build writes `SHA256SUMS.txt` into the program folder and `MaoMaoHelper-v<version>-win64.zip.sha256` into `dist/`; the release package includes `解除文件锁定.cmd`.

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
build_portable.ps1      PyInstaller packaging script (optional signing and checksums)
解除文件锁定.cmd         Clears the Windows Mark of the Web from downloaded files
requirements*.txt       Python dependencies
```

---

## 6. Disclaimer

Full text is shown on first launch and stored in `webui/disclaimer.txt`.

- This software is for personal learning and research only;
- Commercial or illegal use is strictly prohibited;
- You are responsible for any consequences of use;
- Follow your school's course requirements and platform rules.
