<p align="center">
  <img src="webui/assets/logo-github.png" alt="猫猫网课助手 Logo" width="128" height="128">
</p>

<h1 align="center">猫猫网课助手 v2.4.0</h1>

<p align="center">多模块自动学习助手 · 智慧职教 / 优学院</p>

<p align="center">
  <a href="README.md"><strong>简体中文</strong></a> · <a href="README.en.md">English</a>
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
  <a href="https://github.com/MuHuaZiCOD/maomao-course-helper/releases/latest"><strong>下载最新版本</strong></a>
</p>

Windows 10 / 11 免安装便携版。用本机 Edge 接管浏览器，自动处理智慧职教 / 优学院的课件学习。

---

## 一、如何使用

1. 下载 `MaoMaoHelper-v2.4.0-win64.zip`。
2. 解压到任意目录，建议路径不含中文和空格。
3. 双击 `猫猫网课助手.exe`。
4. 第一次启动会弹出「软件公告 / 免责声明」：
   - 阅读满 5 秒；
   - 勾选「我已阅读并同意」；
   - 点「同意并进入」。
   - 同意后会接着弹出当前版本的更新公告，点「我知道了」关闭；
   - 以后每次软件更新完成后第一次启动，也会弹出本次更新内容；
   - 免责声明同意一次后，后续启动不再重复弹出。
5. 顶部选择「智慧职教」或「优学院」，先完成账号登录。
6. 回到「概览」，点「启动浏览器」。
7. 在打开的浏览器里选择课程 / 章节 / 课件，程序会自动接管。
8. 需要停止时，点「停止」或关闭程序窗口。

### 窗口操作

- 拖动顶部标题栏移动窗口；
- 右上角按钮依次为最小化、最大化 / 还原、关闭；
- 双击标题栏可最大化或还原；
- 关闭窗口会同时结束自动化任务。

### 主题与动效

- 入口：右上角齿轮菜单 →「主题与外观」；
- 组件动效 5 档：无 / 低 / 中 / 高 / 完整；
- 组件反馈随等级增强：开关滑块过渡、按钮按下弹性；
- 切换深色 / 浅色时，颜色从按钮向外扩散到整页；
- 状态胶囊文字、标题栏模块名切换带淡入过渡，连续提示会重播上滑过渡；
- 选「无」会关闭全部动画，适合低配机器或远程桌面。

### 智慧职教

- 打开底部 Dock「账号」；
- 点「打开智慧职教登录」；
- 在 SSO 窗口完成登录；
- 回「概览」启动浏览器。

### 学完一章后（自动进入下一模块）

- 页脚出现「下一个课件：暂无」时，程序回到课程首页，按页面上的「已学：x%」进度自动选第一个未完成的模块与课件并继续学习；
- 自动展开模块与小节，按顺序进入第一个未完成课件；测验 / 测试 / 考试 / 作业 / 讨论 / 问卷类条目会跳过，不会代做；
- 所有模块都已 100% 或只剩测验类内容时，不弹窗、不响提示音，安静等待手动选择；
- 需要关闭自动选择时给脚本加 `--no-auto-module`。

### 优学院

- 打开底部 Dock「账号」；
- 输入优学院账号和密码，点「保存账号密码」；
- 回「概览」启动浏览器，程序会自动打开优学院并登录；
- 账号密码保存在本机 `data/ulearning_credentials.json`，不会上传。

### 优学院自动流程

- 自动点击「我知道了 / 跳过所有提示」；
- 你选择课程后，等待 2 秒加载，处理提示后点「课件」；
- 选择学习专题后，进入新标签页自动播放视频；
- 视频出现「已看完 / 已完成」后自动看下一个；
- 练习页自动点击「下一页 → 确定离开 → 继续下一章」；
- 所有专题完成后关闭 UA 学习标签页，保留课程页。

> 如果 Windows 提示「已保护你的电脑」，点「更多信息」→「仍要运行」。
>
> 需要 WebView2 Runtime（Windows 10/11 一般自带）和本机 Edge 浏览器。

---

## 二、扩展

入口：右上角齿轮菜单 →「扩展」，打开扩展窗口，分为「浏览器扩展」和「AI 扩展」两个入口，切换时以波浪不规则圆形扩散到整个窗口。

### 浏览器扩展

- 点「安装 ZIP 扩展」选择压缩包（内部需包含 `manifest.json`），自动解压安装；
- 每个扩展有「智慧职教」「优学院」两个小开关，按模块分别启用；
- 内置 SpeedPilot 位于 `_internal/extensions/speedpilot-extension/`，只能禁用不能删除；
- 手动安装的扩展保存在 `data/extensions/`，启用状态在 `data/extensions.json`。

### AI 扩展

- 开启方式：点「AI 扩展」按钮——未开启时为灰色、下方显示「点击输入密钥开启」，点击弹出密钥窗口；输入有效密钥后按钮变为亮色，两个按钮下方都不再显示文字；
- 进入 AI 扩展页后，左上角「AI 扩展」标题右侧小字显示「剩余 X 小时 X 分」或「永久解锁」；
- 试用密钥状态下工具栏显示「切换密钥」，换成永久密钥后自动隐藏；所有密钥均为一次性密钥，激活即占用，重复使用会提示「该密钥已被使用」；
- 列表读取 `data/AI_Extensions/` 下的 `*.json` 扩展文件；文件夹为空时提示「请点击「添加扩展」按钮添加扩展」；
- 点「添加扩展」会生成一份新扩展（默认名「自定义模型」），下方出现该条目；
- 点条目进入编辑页：名称、API 地址、API Key、模型、推理强度（低 / 中 / 高）；「保存」左侧的「移除该模型」可删除该扩展；
- 程序按 API 地址域名自动识别主流厂商；识别成功后条目名称与图标切换为厂商名称与标识，且名称不可再改；未识别时可自定义改名；
- 扩展文件格式见工作区 `AI_Extensions/README.md`，`AI_Extensions/custom-model.json` 为示例文件，复制到 `data/AI_Extensions/` 即可在界面看到；
- 可识别的厂商：OpenAI、Anthropic Claude、Google Gemini、DeepSeek、通义千问、Kimi 月之暗面、智谱 GLM、豆包 · 火山方舟、腾讯混元、百度文心、讯飞星火、MiniMax、硅基流动、OpenRouter、Azure OpenAI、Groq、xAI、Mistral、Ollama 本地；
- 密钥状态保存在 `data/ai_extension.json`。

### 密钥工具（永久 / 试用 1 天）

- `license_core.py` 为本地密钥解密/校验模块，已随程序打包；`keygen_gui.py` 与 `keygen_dist/猫猫密钥生成器.exe` 为图形化生成器（不随发布包分发）；
- 密钥为 32 位 Base32，每 4 位一组；试用密钥自生成起 24 小时内有效，永久密钥长期有效；
- **一次性密钥（v2）**：每枚密钥只能激活一次，程序把密钥指纹记录在 `data/ai_used_keys.json`，旧版普通密钥已停用；
- 重新打包生成器：`./build_keygen.ps1`（输出 `keygen_dist/猫猫密钥生成器.exe`）。

---

## 三、检查更新

程序启动后会自动检查一次 GitHub 最新版本，也可以在右上角齿轮菜单 →「更新公告」点「检查更新」。检查过程不弹出命令行窗口。

- 检测到新版本时会同步把最新版本的更新说明写入更新公告，并在齿轮菜单「更新公告」旁显示红点；打开「更新公告」页后红点消失；
- 发现新版本后点「下载并安装」，程序会下载对应发布包、替换程序文件并自动重启；
- 更新只替换程序文件，data/ 目录（登录状态、配置、扩展）保留；
- 自动更新仅支持打包版，源码运行会提示使用发布包；
- 下载失败时，可到 Releases 手动下载并覆盖解压；
- 更新日志：%TEMP%/maomao-update.log。

---

## 四、常见问题

**启动按钮是灰色的？**

- 智慧职教需要先完成 SSO 登录；
- 优学院需要先保存账号密码；
- 切换模块后分别检查。

**SmartScreen 拦截？**

点「更多信息」→「仍要运行」。

**提示缺少 WebView2？**

安装 Microsoft Edge WebView2 Runtime。

**免责声明每次启动都出现？**

正常只在首次进入显示；同意状态保存在 `data/disclaimer.json`。删除该文件后会重新显示；如果仍重复，确认 `data` 目录可写。

**优学院账号要重新输入？**

确认 `data/ulearning_credentials.json` 存在；清除账号后需要重新保存。

**优学院没有自动播放？**

确认已选择学习专题，并进入 `ua.ulearning.cn/learnCourse/learnCourse.html`。

**视频看完了不跳下一个？**

等待「已看完 / 已完成」标识出现；若页面结构变化，刷新页面或重新启动任务。

**所有专题完成后没有关闭标签页？**

程序会关闭 `ua.ulearning.cn` 学习页，保留 `courseweb.ulearning.cn` 课程页。

**关闭程序后文件夹删不掉？**

确认程序窗口已完全关闭；旧版 msedgewebview2 进程可能占用，稍等几秒或结束旧进程后再删。

**账号和学习数据在哪里？**

只保存在本机 `data/` 目录；不上传服务器。

**检查更新失败？**

确认能访问 GitHub；也可以直接到 Releases 手动下载。自动更新只支持发布包，源码运行不支持。

**更新会删除账号和设置吗？**

不会。更新只替换程序文件，`data/` 目录保留。

---

## 五、开发与构建

### 从源码运行

```powershell
python -m pip install -r requirements.txt
python gui_app.py
```

### 版本号

以 `gui_app.py` 的 `APP_VERSION` 为唯一来源，同步 WebUI、README 和使用说明：

```powershell
python sync_version.py            # 校验
python sync_version.py --set 2.3.1
python sync_version.py --write
```

### 打包

```powershell
./build_portable.ps1              # 输出 dist/MaoMaoHelper-v<版本>-win64.zip
./build_portable.ps1 -CheckOnly   # 只检查 Python 与版本一致性
./build_portable.ps1 -NoZip       # 只生成解包目录
```

### 测试

```powershell
python tests/test_fixture.py
```

### 应用图标

图标不再单独设计，直接用 `webui/assets/logo.png` 生成：

```powershell
python icon_tool.py            # 生成 webui/assets/app.ico
```

打包脚本会自动执行这一步，并把 ico 嵌进 exe；运行时会再按当前 Logo 生成
`data/app-icon.ico` 作为窗口图标，所以换 Logo 后图标会跟着变。

### 项目结构

```text
gui_app.py              WebUI 后端与更新逻辑
zjy_auto_next.py        Playwright 自动化核心
webui/                  前端页面与资源
extensions/             内置 SpeedPilot 扩展
tests/                  本地离线回归
sync_version.py         版本号同步 / 校验
icon_tool.py           用 Logo 图片生成多尺寸 app.ico
AI_Extensions/          工作区 AI 扩展文件夹（示例扩展与格式说明）
license_core.py         AI 扩展密钥解密与校验（随程序分发）
keygen_gui.py           密钥生成器（图形界面，仅开发使用）
build_keygen.ps1        把密钥生成器打成独立 EXE
build_portable.ps1      PyInstaller 打包脚本
requirements*.txt       Python 依赖
```

---

## 六、免责声明

完整内容见程序启动公告和 `webui/disclaimer.txt`。

- 本软件仅供个人学习和研究使用；
- 严禁商业或非法用途；
- 使用产生的一切后果由用户自行承担；
- 请遵守学校课程要求和平台规则；
- 不会代做作业、测验、视频弹题；
- 倍速过高可能导致平台不记录学习时长；
- 内置字体「诗歌明信片」版权归原作者所有。

本项目不提供任何「代刷」「代考」能力。
