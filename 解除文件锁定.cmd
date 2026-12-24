@echo off
chcp 65001 >nul
setlocal
title 猫猫网课助手 - 解除文件锁定
set "MAOMAO_UNBLOCK_DIR=%~dp0"
echo 正在解除本目录文件的 Windows 网络来源锁定标记（不会删除任何文件）...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$root = $env:MAOMAO_UNBLOCK_DIR; if (-not $root) { exit 1 }; $count = 0; $failed = 0; Get-ChildItem -LiteralPath $root -Recurse -File -ErrorAction SilentlyContinue | ForEach-Object { try { Unblock-File -LiteralPath $_.FullName -ErrorAction SilentlyContinue; if ($?) { $count++ } else { $failed++ } } catch { $failed++ } }; Write-Host ('已处理文件：' + $count + ' 个' + $(if ($failed -gt 0) { '，跳过：' + $failed + ' 个' } else { '' }))"
if errorlevel 1 (
  echo 解除锁定失败，请右键下载的 ZIP 文件，选择「属性」并勾选「解除锁定」后再解压。
) else (
  echo 完成，可以双击「猫猫网课助手.exe」启动。
)
echo.
pause
