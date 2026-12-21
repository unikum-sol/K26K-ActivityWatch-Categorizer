@echo off
rem Opens AW AutoCat (GUI). Use "start.bat --auto" for an unattended run.
cd /d "%~dp0"
if "%~1"=="" (
    start "" pythonw "%~dp0AW-AutoCat.pyw"
) else (
    python "%~dp0aw_autocat.py" %*
)
