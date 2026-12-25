@echo off
rem Double-click to start Chess Coach. The first start sets everything up and needs the internet.
setlocal
cd /d "%~dp0"
title Chess Coach

rem The download from the releases page brings its own Python and engine.
set "RUN=python\python.exe"
if exist "%RUN%" goto run
set "RUN=.venv\Scripts\python.exe"

if exist ".venv\Scripts\python.exe" goto packages
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=python"
if not defined PY goto nopython
echo Setting up. This happens only once...
%PY% -m venv .venv || goto failed

:packages
".venv\Scripts\python.exe" -c "import chess" >nul 2>nul && goto engine
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto failed

:engine
if defined STOCKFISH goto run
if exist "engine\stockfish.exe" goto run
".venv\Scripts\python.exe" tools\get_stockfish.py || goto failed

:run
"%RUN%" -m coach %*
if errorlevel 1 goto failed
exit /b 0

:nopython
echo.
echo Chess Coach needs Python 3.11 or newer.
echo Get it from https://www.python.org/downloads/ and then start this file again.
pause
exit /b 1

:failed
echo.
echo Something went wrong. The message above says what.
pause
exit /b 1
