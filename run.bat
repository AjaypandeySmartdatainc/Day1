@echo off
rem One-click launcher: Python agent backend + Next.js frontend, then opens the browser.
rem Works from any folder: every path is relative to this file.
setlocal EnableExtensions
title Booking Agent launcher
cd /d "%~dp0"

rem Frontend port must match "dev" in frontend\package.json
set "BACKEND_PORT=8010"
set "FRONTEND_PORT=3010"
set "BACKEND_URL=http://127.0.0.1:%BACKEND_PORT%"
set "FRONTEND_URL=http://localhost:%FRONTEND_PORT%"
set "VPY=backend\.venv\Scripts\python.exe"

echo.
echo  ==============================================
echo    Booking Agent  -  Python API + Next.js UI
echo  ==============================================
echo.

where curl >nul 2>nul || (echo curl.exe not found. Windows 10 1803+ or Windows 11 is required.& goto :fail)

rem ---------------------------------------------------------------- Old copies
echo [1/8] Closing old copies and freeing ports %BACKEND_PORT% and %FRONTEND_PORT% ...
rem Close windows left from an earlier run.bat, then stop anything still on our ports.
taskkill /FI "WINDOWTITLE eq Booking Agent - Python backend*" /T /F >nul 2>nul
taskkill /FI "WINDOWTITLE eq Booking Agent - Next.js frontend*" /T /F >nul 2>nul
call :free_port %BACKEND_PORT% || goto :fail
call :free_port %FRONTEND_PORT% || goto :fail
del /q "frontend\.next\dev\lock" >nul 2>nul

rem ---------------------------------------------------------------- Python
echo [2/8] Checking Python 3.10+ ...
set "PY="
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=python"
if not defined PY py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=py -3"
if not defined PY (
  echo Python 3.10 or newer was not found.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  goto :fail
)

echo [3/8] Preparing backend virtual environment and requirements.txt ...
if not exist "%VPY%" (
  %PY% -m venv backend\.venv || (echo Could not create backend\.venv& goto :fail)
)
"%VPY%" -m pip install --disable-pip-version-check -q -r backend\requirements.txt || (echo Installing backend\requirements.txt failed.& goto :fail)
"%VPY%" -m pip check >nul || (echo Some Python packages are incompatible. Run: %VPY% -m pip check& goto :fail)

echo [4/8] Checking API key in backend\.env ...
if not exist "backend\.env" call :ask_key || goto :fail

echo [5/8] Running backend self-checks ...
pushd backend
.venv\Scripts\python.exe test_tools.py || (popd & echo Backend self-checks failed.& goto :fail)
popd

echo [6/8] Starting Python agent backend on %BACKEND_URL% ...
start "Booking Agent - Python backend" /D "%~dp0backend" cmd /k .venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port %BACKEND_PORT%
call :wait "%BACKEND_URL%/health" 60 || (echo The backend did not start. Look at the "Python backend" window for the error.& goto :fail)
echo       Backend is healthy.

rem ---------------------------------------------------------------- Node.js
echo [7/8] Checking Node.js 20.9+ and frontend packages ...
node -e "const [a,b]=process.versions.node.split('.').map(Number);process.exit(a>20||(a===20&&b>=9)?0:1)" >nul 2>nul || (
  echo Node.js 20.9 or newer was not found. Install the LTS version from https://nodejs.org/
  goto :fail
)
pushd frontend
call npm install --no-audit --no-fund --loglevel=error || (popd & echo npm install failed.& goto :fail)
popd

echo [8/8] Starting Next.js frontend on %FRONTEND_URL% ...
start "Booking Agent - Next.js frontend" /D "%~dp0frontend" cmd /k npm run dev
echo       Waiting for the first page compile (can take up to a minute) ...
call :wait "%FRONTEND_URL%" 180 || (echo The frontend did not start. Look at the "Next.js frontend" window for the error.& goto :fail)

start "" "%FRONTEND_URL%"
echo.
echo  All set! The app is open at %FRONTEND_URL%
echo  To stop, close the "Python backend" and "Next.js frontend" windows.
echo.
pause
exit /b 0

rem ---------------------------------------------------------------- helpers
:free_port
rem usage: call :free_port PORT   (stops whatever is listening on PORT, then checks it is free)
for /f "tokens=5" %%p in ('netstat -ano -p tcp ^| findstr /r /c:":%~1 .*LISTENING"') do (
  if not "%%p"=="0" (
    echo       Port %~1 is used by process %%p. Stopping it ...
    taskkill /PID %%p /T /F >nul 2>nul
  )
)
set /a "_tries=10"
:free_port_wait
netstat -ano -p tcp | findstr /r /c:":%~1 .*LISTENING" >nul || exit /b 0
set /a "_tries-=1"
if %_tries% leq 0 (
  echo Port %~1 is still in use and could not be freed.
  echo Close the program using it, or run run.bat as administrator.
  exit /b 1
)
timeout /t 1 /nobreak >nul
goto :free_port_wait

:is_up
curl -s -f -o nul --max-time 3 %1 >nul 2>nul
exit /b %errorlevel%

:wait
rem usage: call :wait URL SECONDS
set /a "_left=%~2"
:wait_loop
call :is_up %1 && exit /b 0
set /a "_left-=1"
if %_left% leq 0 exit /b 1
timeout /t 1 /nobreak >nul
goto :wait_loop

:ask_key
echo.
echo  No API key yet. It will be saved in backend\.env (this file is never committed).
set "SKEY="
set "AKEY="
set /p "SKEY=  Sarvam API key (press Enter to use an Anthropic key instead): "
if not defined SKEY set /p "AKEY=  Anthropic API key: "
if not defined SKEY if not defined AKEY (echo  An API key is required.& exit /b 1)
> "backend\.env" echo SARVAM_API_KEY=%SKEY%
>> "backend\.env" echo ANTHROPIC_API_KEY=%AKEY%
echo  Saved. Edit backend\.env later to change it.
echo.
exit /b 0

:fail
echo.
echo  Setup stopped. Fix the problem above and run run.bat again.
echo.
pause
exit /b 1
