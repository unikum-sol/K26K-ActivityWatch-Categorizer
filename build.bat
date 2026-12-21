@echo off
rem Builds dist\K26K-ActivityWatch-Categorizer.exe (needs Python 3.9+ on Windows).
cd /d "%~dp0"
python build.py
pause
