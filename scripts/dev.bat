@echo off
rem ERP Copilot - 백엔드 + 화면 켜기 (Windows). 끄기: Ctrl+C
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 scripts\dev.py
) else (
  python scripts\dev.py
)
