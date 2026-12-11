# 猫猫网课助手 v2.3.1

Windows 10 / 11 免安装便携版。用本机 Edge 接管浏览器，自动处理智慧职教 / 优学院的课件学习。

下载：[GitHub Releases](https://github.com/MuHuaZiCOD/maomao-course-helper/releases/latest)

---

## 一、如何使用

1. 下载 `MaoMaoHelper-v2.3.1-win64.zip`。
2. 解压到任意目录，建议路径不含中文和空格。
3. 双击 `猫猫网课助手.exe`。
4. 第一次启动会弹出「软件公告 / 免责声明」：
   - 阅读满 5 秒；
   - 勾选「我已阅读并同意」；
   - 点「同意并进入」。
   - 之后启动不再重复弹出。
5. 顶部选择「智慧职教」或「优学院」，先完成账号登录。
6. 回到「概览」，点「启动浏览器」。
7. 在打开的浏览器里选择课程 / 章节 / 课件，程序会自动接管。
8. 需要停止时，点「停止」或关闭程序窗口。

### 窗口操作

- 拖动顶部标题栏移动窗口；
- 右上角按钮依次为最小化、最大化 / 还原、关闭；
- 双击标题栏可最大化或还原；
- 关闭窗口会同时结束自动化任务。

### 智慧职教

- 打开底部 Dock「账号」；
- 点「打开智慧职教登录」；
- 在 SSO 窗口完成登录；
- 回「概览」启动浏览器。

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

## 二、扩展位置

- 程序内入口：底部 Dock「扩展」。
- 内置扩展：`_internal/extensions/speedpilot-extension/`。
- 手动安装的扩展：`data/extensions/`。
- 扩展启用状态：`data/extensions.json`。
- 安装 ZIP 扩展时，压缩包内必须包含 `manifest.json`；可在「扩展」页直接安装、禁用或删除。
- 内置 SpeedPilot 只能禁用，不能删除。

---

## 三、检查更新

程序启动后会自动检查一次 GitHub 最新版本，也可以在「更新公告」页点「检查更新」。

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

### 项目结构

```text
gui_app.py              WebUI 后端与更新逻辑
zjy_auto_next.py        Playwright 自动化核心
webui/                  前端页面与资源
extensions/             内置 SpeedPilot 扩展
tests/                  本地离线回归
sync_version.py         版本号同步 / 校验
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
