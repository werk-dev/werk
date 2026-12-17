@echo off
setlocal EnableDelayedExpansion
set "SCRIPT=%~dp0ws"
for %%P in (python3 python) do (
    %%P -I -B -c "import sys; raise SystemExit(0 if sys.version_info[0] >= 3 else 1)" >nul 2>nul
    if not errorlevel 1 (
        %%P -I -B "%SCRIPT%" %*
        exit /b !errorlevel!
    )
)
py -3 -I -B -c "import sys; raise SystemExit(0)" >nul 2>nul
if not errorlevel 1 (
    py -3 -I -B "%SCRIPT%" %*
    exit /b !errorlevel!
)
echo Werk: Python 3 is missing. Run /werk:tools. 1>&2
exit /b 1
