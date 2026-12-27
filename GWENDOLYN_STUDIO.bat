@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" gwendolyn_studio.py
) else (
    start "" pythonw gwendolyn_studio.py
)
