[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$NoZip
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# 版本号唯一来源：gui_app.py 的 APP_VERSION，由 sync_version.py 读取与校验
$python = Join-Path $env:LOCALAPPDATA "Python/bin/python.exe"
if (-not (Test-Path $python)) { $python = "python" }
& $python -c "import sys" 2>$null
if ($LASTEXITCODE -ne 0) {
    $python = "py"
    & $python -3 -c "import sys" 2>$null
    if ($LASTEXITCODE -ne 0) { throw "未找到可用的 Python 3" }
}
Write-Host "Python: $python"

$version = (& $python sync_version.py --print-version).Trim()
if ($LASTEXITCODE -ne 0 -or -not $version) { throw "读取版本号失败" }
Write-Host "版本: $version"

& $python sync_version.py --check
if ($LASTEXITCODE -ne 0) {
    throw "版本号不一致，请先运行：$python sync_version.py --write"
}

if ($CheckOnly) {
    Write-Host "仅检查：Python、版本号与一致性均通过。"
    return
}

# 应用图标跟随 Logo：每次打包前用 webui/assets/logo.png 重新生成多尺寸 app.ico
$iconSource = Join-Path $PSScriptRoot "webui/assets/logo.png"
$iconTarget = Join-Path $PSScriptRoot "webui/assets/app.ico"
if (Test-Path $iconSource) {
    & $python (Join-Path $PSScriptRoot "icon_tool.py") --source $iconSource --target $iconTarget
    if ($LASTEXITCODE -ne 0) { Write-Host "生成图标失败，继续使用现有 app.ico" }
}

& $python -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot "requirements-build.txt")
if ($LASTEXITCODE -ne 0) { throw "安装打包依赖失败" }

$dist = Join-Path $PSScriptRoot "dist"
$build = Join-Path $PSScriptRoot "build"
New-Item -ItemType Directory -Force -Path $build | Out-Null
$pyArgs = @(
    "-m", "PyInstaller",
    "--noconfirm", "--clean", "--windowed", "--onedir",
    "--name", "猫猫网课助手",
    "--icon", (Join-Path $PSScriptRoot "webui/assets/app.ico"),
    "--distpath", $dist,
    "--workpath", $build,
    "--specpath", $build,
    "--add-data", "$PSScriptRoot/webui;webui",
    "--add-data", "$PSScriptRoot/extensions;extensions",
    "--add-data", "$PSScriptRoot/tests;tests",
    "--collect-all", "playwright",
    "--collect-all", "webview",
    "--collect-all", "pythonnet",
    "--collect-all", "clr_loader",
    "--collect-all", "bottle",
    (Join-Path $PSScriptRoot "gui_app.py")
)
& $python @pyArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }

$appDir = Join-Path $dist "猫猫网课助手"
Copy-Item (Join-Path $PSScriptRoot "README.md") (Join-Path $appDir "README.md") -Force
Copy-Item (Join-Path $PSScriptRoot "使用说明.txt") (Join-Path $appDir "使用说明.txt") -Force
Remove-Item (Join-Path $appDir "data") -Recurse -Force -ErrorAction SilentlyContinue

if ($NoZip) {
    Write-Host "已跳过压缩：$appDir"
    return
}

# 与 GitHub Releases / README 的资产名保持一致
$zip = Join-Path $dist "MaoMaoHelper-v$version-win64.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
# PS 5.1 的 Compress-Archive / CreateFromDirectory 会写反斜杠，这里逐文件写成标准正斜杠
Add-Type -AssemblyName System.IO.Compression | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem | Out-Null
$archive = [IO.Compression.ZipFile]::Open($zip, [IO.Compression.ZipArchiveMode]::Create)
try {
    $root = (Resolve-Path $appDir).Path.TrimEnd([char]92)
    $rootName = Split-Path $root -Leaf
    Get-ChildItem -LiteralPath $root -Recurse -File | ForEach-Object {
        $relative = $_.FullName.Substring($root.Length + 1).Replace([char]92, [char]47)
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $archive, $_.FullName, "$rootName/$relative",
            [IO.Compression.CompressionLevel]::Optimal)
    }
} finally {
    $archive.Dispose()
}
Write-Host "打包完成：$zip"
