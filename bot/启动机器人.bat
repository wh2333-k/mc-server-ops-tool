@echo off
chcp 936 >nul
title 服务器小运营 官方机器人 启动器（测试版）
echo ==========================================
echo   服务器小运营 官方机器人 - 启动器（测试版）
echo   目录：H:\robot\ceshi\bot
echo   （守护模式：崩溃/掉线自动重启）
echo ==========================================
echo.

echo [0/2] 清理测试版残留进程（只匹配 ceshi\bot）...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*ceshi\bot*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; Write-Host ('已清理 PID=' + $_.ProcessId) }"
echo.

echo [1/2] 启动测试版机器人（守护模式）...
start "服务器小运营 测试版" "C:\Users\shaonianyou\AppData\Local\Python\bin\python.exe" "H:\robot\ceshi\bot\guard_bot.py"
echo       守护进程已启动，崩溃/掉线会自动重启。
echo.

echo [2/2] 等待启动...
timeout /t 8 >nul
echo.
echo 提示：
echo  - 请确认 AppID / AppSecret 与配置页一致
echo  - 认证接口监听 8082，测试网页 8899
echo  - 关闭请运行「关闭机器人.bat」
echo.
pause
exit