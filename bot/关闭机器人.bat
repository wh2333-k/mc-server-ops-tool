@echo off
chcp 936 >nul
title 服务器小运营 官方机器人 关闭器（测试版）
echo ==========================================
echo   服务器小运营 官方机器人 - 关闭器（测试版）
echo ==========================================
echo.

echo [1/2] 停止测试版守护进程（guard_bot.py）...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*ceshi\bot*' -and $_.CommandLine -like '*guard_bot.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; Write-Host ('已停止守护 PID=' + $_.ProcessId) }"
echo.

echo [2/2] 停止测试版机器人进程（bot.py）...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*ceshi\bot*' -and $_.CommandLine -like '*bot.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; Write-Host ('已停止机器人 PID=' + $_.ProcessId) }"
echo.

echo 验证测试版残留进程...
powershell -NoProfile -Command "$n = @(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*ceshi\bot*' }).Count; if ($n -eq 0) { Write-Host 'OK：测试版进程已全部关闭' } else { Write-Host ('仍有 ' + $n + ' 个进程残留') }"
echo.
echo Done. 不会影响 H:\robot\zhengshi 的正式版。
echo.
pause