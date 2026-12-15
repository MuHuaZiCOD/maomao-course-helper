[CmdletBinding()]
param(
    [switch]$CheckOnly
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = Join-Path $env:LOCALAPPDATA "Python/bin/python.exe"
if (-not (Test-Path $python)) { $python = "python" }
& $python -c "import sys" 2>$null
if ($LASTEXITCODE -ne 0) { $python = "py" }
Write-Host "Python: $python"

$dist = Join-Path $PSScriptRoot "keygen_dist"
$work = Join-Path $PSScriptRoot "build_keygen"
$icon = Join-Path $PSScriptRoot "webui/assets/app.ico"

if ($CheckOnly) {
    Write-Host "仅检查：Python 与图标路径可用。"
    return
}

& $python -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot "requirements-build.txt")
if ($LASTEXITCODE -ne 0) { throw "安装打包依赖失败" }

New-Item -ItemType Directory -Force -Path $work | Out-Null
$pyArgs = @(
    "-m", "PyInstaller",
    "--noconfirm", "--clean", "--windowed", "--onefile",
    "--name", "猫猫密钥生成器",
    "--distpath", $dist,
    "--workpath", $work,
    "--specpath", $work,
    (Join-Path $PSScriptRoot "keygen_gui.py")
)
if (Test-Path $icon) { $pyArgs += @("--icon", $icon) }
& $python @pyArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包密钥生成器失败" }

$exe = Join-Path $dist "猫猫密钥生成器.exe"
if (-not (Test-Path $exe)) { throw "未找到生成结果：$exe" }
$item = Get-Item $exe
Write-Host ("打包完成：" + $item.FullName + " (" + $item.Length + " bytes)")
