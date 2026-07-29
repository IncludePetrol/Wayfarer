@echo off
REM ---------------------------------------------------------------------------
REM  Wayfarer, started with a visible console.
REM
REM  Same launcher logic as Wayfarer.bat, but keeps the terminal so log output is
REM  visible. Useful when tuning the auto-plot sequence or reporting a problem.
REM ---------------------------------------------------------------------------

setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "WF_PY="

for %%V in (-3.14 -3.13 -3.12 -3.11 -3) do (
    if not defined WF_PY (
        py %%V -c "import PySide6" >nul 2>&1
        if !errorlevel! equ 0 call :resolve py %%V
    )
)

if not defined WF_PY (
    python -c "import PySide6" >nul 2>&1
    if !errorlevel! equ 0 call :resolve python
)

if not defined WF_PY goto :missing

echo Running Wayfarer with "!WF_PY!"
echo Close this window to quit. Log file: %APPDATA%\Wayfarer\wayfarer.log
echo.
"!WF_PY!" -m wayfarer
echo.
echo Wayfarer exited with code %errorlevel%.
pause
exit /b 0


:resolve
for /f "usebackq delims=" %%P in (`%* -c "import sys;print(sys.executable)" 2^>nul`) do set "WF_PY=%%P"
exit /b 0


:missing
echo.
echo   No Python installation on this machine has PySide6 available.
echo   Install it with:  py -3.13 -m pip install -r requirements.txt
echo.
pause
exit /b 1
