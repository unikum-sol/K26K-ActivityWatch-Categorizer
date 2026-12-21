@echo off
rem Opens K26K ActivityWatch Categorizer (GUI). Use "start.bat --auto" for an unattended run.
cd /d "%~dp0"
if "%~1"=="" (
    start "" pythonw "%~dp0K26K-ActivityWatch-Categorizer.pyw"
) else (
    python "%~dp0categorizer.py" %*
)
