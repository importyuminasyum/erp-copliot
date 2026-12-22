@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0.." || exit /b 1
if not exist backend\.venv\Scripts\python.exe goto setup
if not exist frontend\node_modules goto setup
:launch
backend\.venv\Scripts\python.exe -u scripts\showcase.py run --open
if errorlevel 1 goto failed
exit /b 0
:setup
where py >nul 2>nul
if errorlevel 1 goto missing
echo 첫 실행 준비 · 이 폴더에 없는 Python 환경과 화면 의존성만 설치합니다.
py -3.12 -B scripts\showcase_setup.py --install
if errorlevel 1 goto failed
goto launch
:missing
echo Python 3.12와 Windows용 Python 실행기 py, Node.js 24를 설치하고 Docker Desktop을 실행하세요.
:failed
echo 설치와 점검 방법은 docs\showcase.md에 있습니다.
pause
exit /b 1
