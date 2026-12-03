@echo off
setlocal
cd /d "%~dp0..\..\backend"
if not exist .venv\Scripts\python.exe (
  echo Missing backend virtual environment. See START_HERE.md.
  pause
  exit /b 1
)
if not defined BACKEND_PORT set BACKEND_PORT=8000
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port %BACKEND_PORT%
pause
