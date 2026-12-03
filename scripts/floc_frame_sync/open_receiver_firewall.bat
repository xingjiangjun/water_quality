@echo off
net session >nul 2>&1
if not "%ERRORLEVEL%"=="0" (
  echo [ERROR] Right-click this file and choose Run as administrator.
  pause
  exit /b 1
)
netsh advfirewall firewall add rule name="Floc Frame Receiver 8765" dir=in action=allow protocol=TCP localport=8765 profile=domain,private
echo Firewall rule added for TCP 8765 on Domain/Private networks only.
pause
