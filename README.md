<p align="center">
  <img src="webui/assets/logo-github.png" alt="猫猫网课助手 Logo" width="128" height="128">
</p>

<h1 align="center">猫猫网课助手 v2.6.0</h1>

<p align="center">多模块自动学习助手 · 智慧职教 / 优学院 / U校园（旧版）</p>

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
  <img alt="Version" src="https://img.shields.io/badge/Version-v2.6.0-2F5FE0?style=flat">
</p>

<p align="center">
  <a href="https://github.com/MuHuaZiCOD/maomao-course-helper/releases/latest"><strong>下载最新版本</strong></a>
</p>

Windows 10 / 11 免安装便携版。用本机 Edge 接管浏览器，自动处理智慧职教 / 优学院的课件学习，并支持 U校园（旧版）接入 AI 扩展自动答题。

---

## 一、如何使用

1. 下载 `MaoMaoHelper-v2.6.0-win64.zip`。
2. 右键 ZIP →「属性」→ 勾选「解除锁定」→「应用」，再解压到任意目录（建议路径不含中文和空格）；若已解压，可双击程序目录里的 `解除文件锁定.cmd`。
3. 双击 `猫猫网课助手.exe`。
4. 第一次启动会弹出「软件公告 / 免责声明」：
   - 阅读满 5 秒；
   - 勾选「我已阅读并同意」；
   - 点「同意并进入」。
   - 同意后会接着弹出当前版本的更新公告，点「我知道了」关闭；
   - 以后每次软件更新完成后第一次启动，也会弹出本次更新内容；
   - 免责声明同意一次后，后续启动不再重复弹出。
5. 顶部选择「智慧职教」「优学院」或「U校园（旧版）」，先完成账号登录或保存账号密码（U校园、优学院自动答题还需在「AI 扩展」配置答题模型）。
6. 打开底部 Dock「账号」：登录或保存账号后会自动同步个人中心头像、姓名与课程卡片；点击课程卡片即可选择要学习的课程。
7. 回到「概览」，点「启动浏览器」。已选课程会自动进入；未选择课程时仍可在打开的浏览器里手动选择课程 / 章节 / 课件。
8. 自动化浏览器默认静音；需要停止时，点「停止」或关闭程序窗口。

### 窗口操作

- 拖动顶部标题栏移动窗口；
- 右上角按钮依次为最小化、最大化 / 还原、关闭；
- 双击标题栏可最大化或还原；
- 关闭窗口会同时结束自动化任务。

### 主题与动效

- 入口：右上角齿轮菜单 →「主题与外观」；
- 组件动效 5 档：无 / 低 / 中 / 高 / 完整；
- 组件反馈随等级增强：开关滑块过渡、按钮按下弹性；
- 界面颜色支持浅色 / 深色 / 跟随系统；切换时颜色从按钮向外扩散到整页（跟随系统会随 Windows 外观自动切换）；
- 主题色支持自定义 RGB 或跟随桌面（读取系统强调色与壁纸主色并列出多种颜色），同步作用于按钮、开关、聚焦发光与 Dock 选中颜色；
- 状态胶囊文字、标题栏模块名切换带淡入过渡，连续提示会重播上滑过渡；
- 选「无」会关闭全部动画，适合低配机器或远程桌面。

### 智慧职教

- 打开底部 Dock「账号」；
- 点「扫码登录智慧职教」，软件会静默获取登录二维码并在弹窗中显示；
- 使用微信或「智慧职教+」APP 扫码登录，成功后自动保存会话并关闭弹窗，登录进程随即结束；
- 账号页会显示个人中心头像、姓名、学校 / 班级，并自动并行同步学习空间课程（通常 1～2 秒完成）；
- 课程以正方形卡片展示封面、课程名、班级、主持教师与学期，点击卡片即可选择要学习的课程；
- 回「概览」启动浏览器；已选课程会自动进入并继续第一个未完成模块。

### 学完一章后（自动进入下一模块）

- 页脚出现「下一个课件：暂无」时，程序回到课程首页，按页面上的「已学：x%」进度自动选第一个未完成的模块与课件并继续学习；
- 自动展开模块与小节，按顺序进入第一个未完成课件；测验 / 测试 / 考试 / 作业 / 讨论 / 问卷类条目会跳过，不会代做；
- 所有模块都已 100% 或只剩测验类内容时，不弹窗、不响提示音，安静等待手动选择；
- 需要关闭自动选择时给脚本加 `--no-auto-module`。

### 优学院

- 打开底部 Dock「账号」；
- 输入优学院账号和密码，点「保存账号密码」；
- 账号页「AI 答题模型」下拉用于选择自动做题模型（与 U校园共用「AI 扩展」中的完整配置），未配置时答题页面将无法自动作答；
- 保存后程序会静默登录一次，读取个人中心头像、姓名，并同步 `courseweb.ulearning.cn` 课程列表（课程名 / 教师 / 班级）；
- 账号页「登录运行日志」会实时显示登录与同步的各阶段耗时，失败原因也会直接显示；同步通常 3～6 秒完成；
- 课程以正方形卡片展示在账号页，点击卡片即可选择要学习的课程；
- 账号密码保存在本机 `data/ulearning_credentials.json`，不会上传；头像与课程缓存保存在 `data/ulearning_avatar.img`、`data/ulearning_profile_cache.json`，最近一次同步日志保存在 `data/ulearning_sync.log`。

### 优学院自动流程

- 自动点击「我知道了 / 跳过所有提示」；
- 启动后自动登录；已选课程时直接进入该课程并打开「课件」，未选课程时等你选课后自动打开「课件」；
- 在课件页自动识别未完成的专题 / 章节（兼容「开始学习」「继续学习」及下拉入口等），逐个进入学习；学完后刷新列表继续下一个；
- 学习页在新标签页自动播放视频，出现「已看完 / 已完成」后看下一个；
- 练习 / 答题页面会自动调用已选 AI 模型作答（单选、多选、判断、填空、完形选词、排序、简答等题型），提交后继续下一页；未配置模型或作答失败时才会回退跳过；
- 全部未完成专题完成后关闭学习标签页，保留课程页；无法自动进入的专题会跳过并继续。

### U校园（旧版）

- 打开底部 Dock「账号」，在 U校园账号卡片输入账号和密码，点「保存账号密码」；
- 保存后程序会静默登录 `https://sso.unipus.cn/sso/login`，读取学生主页 `https://u.unipus.cn/user/student` 的头像、姓名与课程列表；
- 账号页「AI 答题模型」用于选择答题模型：请先在右上角齿轮菜单 →「扩展」→「AI 扩展」中配置 API 地址、API Key 与模型，未配置完整时「启动浏览器」保持禁用；
- 账号页新增「语音合成（语音题）」下拉：语音跟读题优先读取页面原音频注入麦克风；获取不到原音频时可回退本地语音（Windows 系统英文语音，免费），或选择在「AI 扩展 → 添加模型 → 语音模型」中配置好的 TTS 语音模型；AI 合成失败会自动回退本地语音；
- 课程卡片显示班级、激活状态与分组（校内课程 / 自主学习），点击卡片即可选择要学习的课程；
- 「登录运行日志」实时显示登录、读取学生主页、下载头像、关闭浏览器与同步结果；
- 账号密码保存在本机 `data/unipus_credentials.json`，头像与课程缓存保存在 `data/unipus_avatar.img`、`data/unipus_profile_cache.json`，最近一次同步日志保存在 `data/unipus_sync.log`，已选课程保存在 `data/unipus_selected_course.json`，语音合成配置保存在 `data/unipus_tts_config.json`。

### U校园（旧版）自动答题

- 启动后自动登录并进入已选课程的课程目录，点击「继续学习」进入学习页；未选择课程时可在浏览器中手动进入；
- 自动遍历顶部标签、二级题目（如 Exercises 下的 Reading Out / Getting the Message / Using the Right Word 等）与侧栏目录，逐个完成所有题目；
- 自动识别当前页面的单选、多选、填空、下拉选择、拖动选词填空、拖动匹配 / 排序与翻译 / 改写题，并汇总该小节的课件文字与图片（文章、阅读材料、题目配图）随题目一起发送给已选的 AI 扩展模型；API 多模态模型可直接读取图片，接口不支持图片时会自动降级为纯文字课件资料；
- 语音跟读 / 口语类题目（如 Words and Expressions 的词汇卡）优先读取页面原音频（单词卡原音、口语题原音）注入浏览器麦克风，由页面原生录音与评分流程完成作答；获取不到原音频时回退本地 / AI 语音合成；得分低于 70 分会自动重新作答（最多 3 次）；
- 自动点击「提交 / 提交答案 / 下一题」，处理确认弹窗并进入下一题或下一个教程标签 / 菜单节点；
- 支持下拉菜单题与鼠标拖动组件题（拖动选词填空、拖动匹配 / 排序）；自动答题带拟人操作间隔，检测到平台「操作太频繁 / 请稍后再试 / 限流」提示时会自动暂停等待并重试；
- AI 接口兼容 OpenAI 兼容接口、Anthropic 与 Gemini，可在「AI 扩展」中随时切换模型。

> 如果 Windows 提示「已保护你的电脑」，点「更多信息」→「仍要运行」；如果被「智能应用控制」阻止，请查看下方常见问题或 GitHub 置顶的「问题解决」。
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

- 开启方式：点「AI 扩展」按钮——未开启时为灰色、下方显示「点击输入密钥开启」，点击弹出密钥窗口；输入有效密钥后按钮变为可进入状态；
- 列表读取 `data/AI_Extensions/` 下的 `*.json` 扩展文件；
- 点「添加扩展」会生成一份新扩展（默认名「自定义模型」），下方出现该条目；
- 点条目进入编辑页：名称、API 地址、API Key、模型、推理强度（低 / 中 / 高）；「保存」左侧的「移除该模型」可删除该扩展；
- 程序按 API 地址域名自动识别主流厂商；识别成功后条目名称与图标切换为厂商名称与标识，且名称不可再改；未识别时可自定义改名；
- 扩展文件格式见工作区 `AI_Extensions/README.md`，`AI_Extensions/custom-model.json` 为示例文件，复制到 `data/AI_Extensions/` 即可在界面看到；
- 可识别的厂商：OpenAI、Anthropic Claude、Google Gemini、DeepSeek、通义千问、Kimi 月之暗面、智谱 GLM、豆包 · 火山方舟、腾讯混元、百度文心、讯飞星火、MiniMax、硅基流动、OpenRouter、Azure OpenAI、Groq、xAI、Mistral、Ollama 本地；
- U校园与优学院「AI 答题模型」下拉框读取这里的完整配置（API 地址、API Key、模型均填写后才算就绪），状态接口不会返回 API Key；
- 点「添加扩展」先在「答题模型 / 语音模型」之间选择类型：答题模型按「国内 / 国外」分类，语音模型列出通义千问 Qwen-TTS、硅基流动 CosyVoice2 / Fish Speech、MiniMax Speech-02、OpenAI TTS、Google Gemini TTS、ElevenLabs、Azure AI Speech、Groq PlayAI TTS、Deepgram Aura 与自定义兼容语音模型等国内外主流 TTS；选择后自动预填 API 地址、默认模型、音色，编辑页中仍可手动修改，并按域名自动识别厂商；
- 「移除该模型」使用软件内确认弹窗（取消 / 确认），不会再弹出浏览器原生警告框；
- 编辑页模型一栏提供「自动识别（模型）」按钮：使用当前 API 地址和 API Key 读取可用模型列表，点击识别出的模型即可填入；
- 新增「提示词注入」：默认「仅需给我提供题目和答案即可，不需要有任何与题目无关的词语出现在输出里」，会附加在答题系统提示词末尾，留空则不额外注入；

## 三、检查更新

程序启动后会自动检查一次 GitHub 最新版本，也可以在右上角齿轮菜单 →「更新公告」点「检查更新」。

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

**Windows 提示「已保护你的电脑」（SmartScreen）？**

点「更多信息」→「仍要运行」。程序是免安装便携版，首次运行时 SmartScreen 可能给出这一提示；也可先右键 ZIP →「属性」→ 勾选「解除锁定」再解压，减少后续文件被拦截。

**文件被 Windows 锁定 / 提示「此文件已被阻止」？**

浏览器下载的 ZIP 可能带有 Windows 网络来源标记（Mark of the Web），解压后的 exe / dll 会继承该标记。推荐先右键 ZIP →「属性」→ 勾选「解除锁定」→「应用」，再解压；已经解压时，双击程序目录里的 `解除文件锁定.cmd`，或在程序目录打开 PowerShell 执行 `Get-ChildItem -Recurse -File | Unblock-File`。程序启动和自动更新也会自动清理自身目录中的该标记。

**被 Windows 11「智能应用控制」阻止 / 提示无法运行？**

智能应用控制不允许对单个应用放行：未签名或云端可信度不足的程序会被直接阻止。可以等待使用受信任证书签名的版本；或在「Windows 安全中心 → 应用和浏览器控制 → 智能应用控制」中由你自行关闭（关闭后能否重新开启取决于 Windows 版本，请评估风险）。企业 / 学校管理的设备可能受策略限制，需要联系管理员。详见 GitHub Issues 置顶的「问题解决」。

**提示缺少 WebView2？**

安装 Microsoft Edge WebView2 Runtime。

**免责声明每次启动都出现？**

正常只在首次进入显示；同意状态保存在 `data/disclaimer.json`。删除该文件后会重新显示；如果仍重复，确认 `data` 目录可写。

**优学院账号要重新输入？**

确认 `data/ulearning_credentials.json` 存在；清除账号后需要重新保存。

**优学院没有自动播放？**

确认已保存账号密码并同步出课程卡片；已选课程时启动会自动打开「课件」并进入未完成专题，未选课程时请先在浏览器里选择课程。若仍有部分专题无法自动进入，程序会跳过并继续其他未完成专题。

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

#### 代码签名与校验

未配置证书时默认生成未签名构建。配置受信任代码签名证书后，脚本会签名 `猫猫网课助手.exe` 并校验签名：

```powershell
# 证书已导入当前用户 / 本机证书存储
$env:MAOMAO_SIGN_THUMBPRINT = "证书指纹"
./build_portable.ps1

# 或使用 PFX 文件（密码只通过环境变量传入）
$env:MAOMAO_SIGN_PFX = "C:\\path\\codesign.pfx"
$env:MAOMAO_SIGN_PFX_PASSWORD = "证书密码"
./build_portable.ps1

# 可选：时间戳服务（默认 http://timestamp.digicert.com）与强制签名
$env:MAOMAO_SIGN_TIMESTAMP_URL = "http://timestamp.digicert.com"
$env:MAOMAO_REQUIRE_SIGN = "1"
```

构建会在程序目录生成 `SHA256SUMS.txt`，压缩后在 `dist/` 生成 `MaoMaoHelper-v<版本>-win64.zip.sha256`；发布包内附 `解除文件锁定.cmd`。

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
build_portable.ps1      PyInstaller 打包脚本（含可选代码签名与校验）
解除文件锁定.cmd         清理下载文件的 Windows 网络来源标记
requirements*.txt       Python 依赖
```

---

## 六、免责声明

完整内容见程序启动公告和 `webui/disclaimer.txt`。

- 本软件仅供个人学习和研究使用；
- 严禁商业或非法用途；
- 使用产生的一切后果由用户自行承担；
- 请遵守学校课程要求和平台规则；