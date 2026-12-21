@echo off
rem ERP Copilot - ERPNext 한 번에 설치 (Windows)
rem 사용법: 저장소 폴더에서  erp\install.bat
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 erp\install.py
) else (
  python erp\install.py
)
if errorlevel 1 (
  echo 설치 중 문제가 생겼어요. 위 메시지를 확인해 주세요.
  pause
  exit /b 1
)
pause
