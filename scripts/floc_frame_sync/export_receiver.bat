@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\python.exe" (
  echo [ERROR] Missing runtime\python.exe.
  pause
  exit /b 1
)
"runtime\python.exe" -X utf8 export_bundle.py --config server_config.json
echo Exit code: %ERRORLEVEL%
pause
