@echo off
title VISION LIVE - realtime prices + algorithm
setlocal EnableDelayedExpansion
set "VL=%USERPROFILE%\vision_live"
set "RAW=https://raw.githubusercontent.com/16VITAWS/market-scanner/main/runner"
if not exist "%VL%" mkdir "%VL%"
cd /d "%VL%"

echo.
echo  VISION LIVE - realtime NSE prices (Shoonya / Angel One free API) and the VISION AI algorithm.
echo  Default mode is PAPER: no real money moves. Nothing here is investment advice.
echo.

call :findpy
if not defined PYEXE (
  echo  Installing Python (one time, about 2 minutes^)...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  call :findpy
)
if not defined PYEXE (
  echo  Python could not be found after installing. Restart the computer and double-click VISION-LIVE again.
  pause
  exit /b
)
echo  Using Python: !PYEXE!

echo  Getting the latest VISION LIVE program...
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing '%RAW%/vision_live.py' -OutFile 'vision_live.new' -TimeoutSec 40; if ((Get-Item 'vision_live.new').Length -gt 100000) { Move-Item -Force 'vision_live.new' 'vision_live.py' } } catch { }; try { Invoke-WebRequest -UseBasicParsing '%RAW%/requirements-live.txt' -OutFile 'requirements-live.txt' -TimeoutSec 20 } catch { }"
if not exist vision_live.py (
  echo  Could not download the program. Check the internet connection and try again.
  pause
  exit /b
)
fc /b requirements-live.txt requirements-live.done >nul 2>&1
if errorlevel 1 (
  echo  Installing the program's parts (only when they change^)...
  "!PYEXE!" -m pip install --quiet --disable-pip-version-check --timeout 20 --retries 1 -r requirements-live.txt && copy /y requirements-live.txt requirements-live.done >nul
)

if not exist settings.env (
  "!PYEXE!" -c "import vision_live as v; v.load_settings()"
  echo.
  echo  FIRST TIME: Notepad will open your settings file.
  echo  Paste your 3 Shoonya details (SHOONYA_UID, SHOONYA_CLIENT_ID, SHOONYA_SECRET^) after the = signs, save, close Notepad.
  echo  Each morning click 'Login to Shoonya' on the live screen and log in on Shoonya's own page.
  echo  They stay only on this computer.
  echo.
  notepad settings.env
)

rem start automatically (minimized) every time Windows starts - the portal then always finds it
set "SU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\16VITAWS-LIVE-autostart.bat"
> "%SU%" echo @echo off
>> "%SU%" echo cd /d "%VL%"
>> "%SU%" echo powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing '%RAW%/vision_live.py' -OutFile 'vision_live.new' -TimeoutSec 40; Move-Item -Force 'vision_live.new' 'vision_live.py' } catch { }"
>> "%SU%" echo start "16VITAWS LIVE" /min "!PYEXE!" vision_live.py
echo  16VITAWS LIVE will now also start by itself whenever Windows starts.
start "" https://16vitaws.github.io/market-scanner/#algo
"!PYEXE!" vision_live.py
pause
exit /b

:findpy
set "PYEXE="
for %%P in ("%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" "%ProgramFiles%\Python312\python.exe" "%ProgramFiles%\Python313\python.exe") do (
  if not defined PYEXE if exist "%%~P" set "PYEXE=%%~P"
)
if not defined PYEXE (
  for /f "delims=" %%P in ('where python 2^>nul ^| findstr /v /i "WindowsApps"') do if not defined PYEXE set "PYEXE=%%P"
)
exit /b
