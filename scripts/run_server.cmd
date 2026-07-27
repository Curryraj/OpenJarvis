@echo off
REM Start the OpenJarvis API server at log on so the cockpit always has a backend.
REM Called by Windows Task Scheduler. Full uv path because Task Scheduler lacks the
REM user PATH (the harness uv under AppData\Local\hermes is invisible to it).
setlocal
set "REPO=C:\Users\jaiyd\OneDrive\Desktop\OpenJarvis"
set "UV=C:\Users\jaiyd\AppData\Local\Microsoft\WinGet\Packages\astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe\uv.exe"
set "LOGDIR=C:\Users\jaiyd\.openjarvis\logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
cd /d "%REPO%"
echo ==== autostart %DATE% %TIME% ==== >> "%LOGDIR%\autostart.log"
REM jarvis start exits non-zero when a server is already running; harmless.
"%UV%" run jarvis start --host 127.0.0.1 --port 8000 >> "%LOGDIR%\autostart.log" 2>&1
endlocal
