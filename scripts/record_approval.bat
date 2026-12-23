@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0.." || exit /b 1
where py >nul 2>nul || goto missing
py -3.11 -V || goto missing
where node >nul 2>nul || goto missing
if /i "%~1"=="--check" goto check
where docker >nul 2>nul || goto missing
docker port erp-copilot-showcase-web-1 8080 2>nul | findstr /L /X "127.0.0.1:18348" >nul
if not errorlevel 1 goto run
echo 전용 ERPNext 준비 중입니다. Docker Desktop의 Linux 컨테이너를 사용하세요.
py -3.12 -B scripts\showcase_setup.py --install || goto failed
backend\.venv\Scripts\python.exe -u scripts\showcase.py prepare || goto failed
:run
py -3.11 -X utf8 portal\record_approval.py || goto failed
exit /b 0
:check
py -3.11 -X utf8 portal\record_approval.py --check || goto failed
exit /b 0
:missing
echo Python 3.11, Python 3.12, py 실행기, Docker Desktop, Node.js 24를 확인하세요.
:failed
echo portal\RECORDING.md에서 설치 및 오류 해결 방법을 확인하세요.
if /i not "%~1"=="--check" pause
exit /b 1
