@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0.." || exit /b 1
py -3.11 -X utf8 portal\record_approval.py --desk
if not errorlevel 1 exit /b 0
echo 전용 ERPNext와 품질검사 초안 저장 결과, Edge 또는 Chrome 설치를 확인하세요.
pause
exit /b 1
