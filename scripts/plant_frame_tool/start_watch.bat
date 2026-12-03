@echo off
setlocal
cd /d "%~dp0"
set "PYTHON_EXE=%~dp0runtime\python.exe"
if not exist "%PYTHON_EXE%" (
  echo Missing runtime\python.exe. See README.md for OFFLINE preparation.
  pause
  exit /b 1
)
set "EXTRACTOR=%~dp0plant_frame_extractor.py"
if not exist "%EXTRACTOR%" set "EXTRACTOR=%~dp0..\plant_frame_extractor.py"
"%PYTHON_EXE%" -X utf8 "%EXTRACTOR%" --config "%~dp0config.json" %*
set "RESULT=%ERRORLEVEL%"
echo Exit code: %RESULT%. 0=success/stopped; 1=check output logs.
pause
exit /b %RESULT%
