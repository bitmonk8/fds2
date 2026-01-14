@echo off
REM This script forwards all arguments to the Python epic.py script

REM Ensure dependencies are installed (fast when already satisfied)
pip install -r "%~dp0tools\epic\requirements.txt" --quiet --disable-pip-version-check >nul 2>&1

REM Set Cairo DLL path for cairosvg (GTK3 runtime)
set "CAIROCFFI_DLL_DIRECTORIES=C:\Program Files\GTK3-Runtime Win64\bin"

REM Disable Claude Code auto-updater to prevent mid-session interference
set "DISABLE_AUTOUPDATER=1"

python tools/epic/epic.py %*
