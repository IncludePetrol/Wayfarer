@echo off
REM ---------------------------------------------------------------------------
REM  Wayfarer - route assistant for Elite Dangerous
REM
REM  Finds a Python that actually has PySide6 installed and launches the app with
REM  that interpreter's pythonw.exe, so no console window sits behind the game.
REM  Probing beats trusting PATH: a machine can easily have several Pythons, and
REM  the first one on PATH is often not the one with the dependencies.
REM ---------------------------------------------------------------------------

setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "WF_PY="

REM --- ask the py launcher, newest interpreter first ---
for %%V in (-3.14 -3.13 -3.12 -3.11 -3) do (
    if not defined WF_PY (
        py %%V -c "import PySide6" >nul 2>&1
        if !errorlevel! equ 0 call :resolve py %%V
    )
)

REM --- fall back to whatever "python" means here ---
if not defined WF_PY (
    python -c "import PySide6" >nul 2>&1
    if !errorlevel! equ 0 call :resolve python
)

if not defined WF_PY goto :missing

start "" "!WF_PY!" -m wayfarer
exit /b 0


:resolve
REM Print the windowed interpreter that sits alongside the one we just tested.
for /f "usebackq delims=" %%P in (`%* -c "import os,sys;print(os.path.join(sys.base_prefix,'pythonw.exe'))" 2^>nul`) do set "WF_PY=%%P"
if defined WF_PY if not exist "!WF_PY!" (
    REM Some builds ship no pythonw.exe; use the console binary rather than fail.
    for /f "usebackq delims=" %%P in (`%* -c "import sys;print(sys.executable)" 2^>nul`) do set "WF_PY=%%P"
)
exit /b 0


:missing
echo.
echo   Wayfarer could not start.
echo.
echo   No Python installation on this machine has PySide6 available.
echo   Install Python 3.11 or newer from python.org, then run:
echo.
echo       pip install -r requirements.txt
echo.
echo   If you have several Pythons installed, make sure you install into the
echo   same one you intend to run Wayfarer with, for example:
echo.
echo       py -3.13 -m pip install -r requirements.txt
echo.
pause
exit /b 1
