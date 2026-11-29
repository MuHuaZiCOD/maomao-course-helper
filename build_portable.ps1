$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = Join-Path $env:LOCALAPPDATA "Python\bin\python.exe"
if (-not (Test-Path $python)) {
    $python = "python"
}

Write-Host "Python: $python"
& $python -m pip install --disable-pip-version-check --upgrade pyinstaller pywebview
if ($LASTEXITCODE -ne 0) { throw "安装打包依赖失败" }

& $python -m PyInstaller `
    --noconfirm --clean --windowed --onedir `
    --name 猫猫网课助手 `
    --distpath "$PSScriptRoot\dist" `
    --workpath "$PSScriptRoot\build" `
    --specpath "$PSScriptRoot\build" `
    --add-data "$PSScriptRoot\webui;webui" `
    --add-data "$PSScriptRoot\extensions;extensions" `
    --add-data "$PSScriptRoot\tests;tests" `
    --collect-all playwright `
    --collect-all webview `
    --collect-all pythonnet `
    --collect-all clr_loader `
    --collect-all bottle `
    "$PSScriptRoot\gui_app.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }

Copy-Item "$PSScriptRoot\README.md" "$PSScriptRoot\dist\猫猫网课助手\README.md" -Force
Copy-Item "$PSScriptRoot\使用说明.txt" "$PSScriptRoot\dist\猫猫网课助手\使用说明.txt" -Force
Remove-Item "$PSScriptRoot\dist\猫猫网课助手\data" -Recurse -Force -ErrorAction SilentlyContinue

$zip = "$PSScriptRoot\dist\猫猫网课助手-v2.2.0-win64.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path "$PSScriptRoot\dist\猫猫网课助手" -DestinationPath $zip -CompressionLevel Optimal

Write-Host "打包完成：$zip"




