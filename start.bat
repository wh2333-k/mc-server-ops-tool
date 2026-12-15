@echo off
chcp 936 >nul
title 服务器小运营 工具
cd /d "%~dp0"
python start.py
pause
