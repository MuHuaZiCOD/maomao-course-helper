[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$NoZip,
    [string]$SignThumbprint = "",
    [string]$SignPfx = "",
    [string]$SignPfxPassword = "",
    [string]$TimestampUrl = "",
    [switch]$RequireSign
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# 代码签名配置：优先使用当前用户/本机证书存储中的证书指纹，或临时导入 PFX（密码只从环境变量读取）
if (-not $SignThumbprint) { $SignThumbprint = [string]$env:MAOMAO_SIGN_THUMBPRINT }
if (-not $SignPfx) { $SignPfx = [string]$env:MAOMAO_SIGN_PFX }
if (-not $SignPfxPassword) { $SignPfxPassword = [string]$env:MAOMAO_SIGN_PFX_PASSWORD }
if (-not $TimestampUrl) {
    if ($env:MAOMAO_SIGN_TIMESTAMP_URL) { $TimestampUrl = [string]$env:MAOMAO_SIGN_TIMESTAMP_URL }
    else { $TimestampUrl = "http://timestamp.digicert.com" }
}
$requireSignFlag = $RequireSign -or (@("1", "true", "yes") -contains ([string]$env:MAOMAO_REQUIRE_SIGN).ToLowerInvariant())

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

if ($requireSignFlag -and -not $SignThumbprint -and -not $SignPfx) {
    throw "已启用 MAOMAO_REQUIRE_SIGN，但未配置签名证书（MAOMAO_SIGN_THUMBPRINT 或 MAOMAO_SIGN_PFX）"
}
if ($SignPfx -and -not $SignPfxPassword) {
    throw "使用 PFX 签名时必须提供证书密码（MAOMAO_SIGN_PFX_PASSWORD）"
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
$unblockHelper = Join-Path $PSScriptRoot "解除文件锁定.cmd"
if (Test-Path -LiteralPath $unblockHelper) {
    Copy-Item -LiteralPath $unblockHelper -Destination (Join-Path $appDir "解除文件锁定.cmd") -Force
}
Remove-Item (Join-Path $appDir "data") -Recurse -Force -ErrorAction SilentlyContinue

# ---------- 代码签名（可选，配置后自动执行并校验） ----------
$exePath = Join-Path $appDir "猫猫网课助手.exe"
$signRequested = [bool]$SignThumbprint -or [bool]$SignPfx
if ($signRequested) {
    if (-not (Test-Path -LiteralPath $exePath)) { throw "未找到待签名程序：$exePath" }
    $tempCert = $null
    try {
        $cert = $null
        if ($SignThumbprint) {
            $thumb = ($SignThumbprint -replace "\s", "").ToUpperInvariant()
            foreach ($store in @("Cert:\CurrentUser\My", "Cert:\LocalMachine\My")) {
                try {
                    $found = Get-ChildItem -Path $store -CodeSigningCert -ErrorAction SilentlyContinue |
                        Where-Object { $_.Thumbprint.ToUpperInvariant() -eq $thumb } | Select-Object -First 1
                    if ($found) { $cert = $found; break }
                } catch {}
            }
            if (-not $cert) { throw "未在证书存储中找到代码签名证书：$thumb" }
        } else {
            if (-not (Test-Path -LiteralPath $SignPfx)) { throw "签名证书文件不存在：$SignPfx" }
            $secure = ConvertTo-SecureString $SignPfxPassword -AsPlainText -Force
            $imported = Import-PfxCertificate -FilePath $SignPfx -CertStoreLocation "Cert:\CurrentUser\My" -Password $secure -ErrorAction Stop
            $cert = $imported
            $tempCert = $imported
        }
        if (-not $cert.HasPrivateKey) { throw "代码签名证书不包含私钥" }
        Write-Host ("使用代码签名证书：" + $cert.Subject + " (" + $cert.Thumbprint + ")")
        $sigResult = Set-AuthenticodeSignature -LiteralPath $exePath -Certificate $cert -HashAlgorithm SHA256 -TimestampServer $TimestampUrl -ErrorAction Stop
        $check = Get-AuthenticodeSignature -LiteralPath $exePath -ErrorAction Stop
        if ([string]$check.Status -ne "Valid") {
            throw ("签名校验失败：" + [string]$check.Status + " " + [string]$check.StatusMessage)
        }
        Write-Host ("签名成功：" + $check.SignerCertificate.Subject)
    } finally {
        if ($tempCert) {
            try { Remove-Item -LiteralPath ("Cert:\CurrentUser\My\" + $tempCert.Thumbprint) -Force -ErrorAction SilentlyContinue } catch {}
        }
    }
} elseif ($requireSignFlag) {
    throw "已启用 MAOMAO_REQUIRE_SIGN，但未提供签名证书"
} else {
    Write-Host "未配置代码签名证书，跳过签名（当前为未签名构建）"
}

# ---------- 校验值文件 ----------
$sumPath = Join-Path $appDir "SHA256SUMS.txt"
try {
    $exeHash = (Get-FileHash -LiteralPath $exePath -Algorithm SHA256).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText($sumPath, ($exeHash + "  猫猫网课助手.exe" + [Environment]::NewLine), (New-Object Text.UTF8Encoding($false)))
    Write-Host ("程序 SHA256：" + $exeHash)
} catch {
    Write-Host ("生成 SHA256SUMS.txt 失败：" + $_.Exception.Message)
}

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
$zipHash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
$zipName = Split-Path -Leaf $zip
$zipShaPath = Join-Path $dist ($zipName + ".sha256")
[IO.File]::WriteAllText($zipShaPath, ($zipHash + "  " + $zipName + [Environment]::NewLine), (New-Object Text.UTF8Encoding($false)))
Write-Host ("打包完成：" + $zip)
Write-Host ("发布包 SHA256：" + $zipHash)
Write-Host ("校验文件：" + $zipShaPath)
