@echo off
setlocal

rem Launcher for tools\installer\install.py (Windows cmd).
rem Arguments are passed through.

where uv >nul 2>&1
if errorlevel 1 (
    echo Error: 'uv' is not installed. 1>&2
    echo See https://docs.astral.sh/uv/getting-started/installation/ 1>&2
    exit /b 2
)

rem Run installer using uv.
uv run --project "%~dp0tools\installer" "%~dp0tools\installer\install.py" %*

exit /b %ERRORLEVEL%