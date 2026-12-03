@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\python.exe" (
  echo [ERROR] Missing runtime\python.exe.
  pause
  exit /b 1
)
"runtime\python.exe" -X utf8 client.py --config client_config.json --check
echo Exit code: %ERRORLEVEL%
pause
