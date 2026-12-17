@echo off
setlocal EnableDelayedExpansion
set "HOOK=%~dp0ws-hook"
for %%P in (python3 python) do (
    %%P -I -B -c "import sys; raise SystemExit(0 if sys.version_info[0] >= 3 else 1)" >nul 2>nul
    if not errorlevel 1 (
        %%P -I -B "%HOOK%" %*
        exit /b %errorlevel%
    )
)
py -3 -I -B -c "import sys; raise SystemExit(0)" >nul 2>nul
if not errorlevel 1 (
    py -3 -I -B "%HOOK%" %*
    exit /b %errorlevel%
)
if /i "%WERK_HARNESS%"=="antigravity" (
    echo {}
    exit /b 0
)
if defined PLUGIN_ROOT if not defined CLAUDE_PLUGIN_ROOT (
    echo {}
    exit /b 0
)
set "D=%CD%"
set "FOUND="
:walk
if exist "%D%\_meta\workspace.json" set "FOUND=1" & goto :donewalk
if exist "%D%\werk\_meta\workspace.json" set "FOUND=1" & goto :donewalk
for %%I in ("%D%\..") do set "PARENT=%%~fI"
if /i "%PARENT%"=="%D%" goto :donewalk
set "D=%PARENT%"
goto :walk
:donewalk
if not defined FOUND exit /b 0
if /i "%~1"=="brief" echo Werk: Python 3 is missing. Run /werk:tools.
exit /b 0
