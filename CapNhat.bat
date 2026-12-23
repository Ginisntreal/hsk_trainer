@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PYTHON_EXE=python"
if exist "python_portable\python.exe" (
    set "PYTHON_EXE=python_portable\python.exe"
) else if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=.venv\Scripts\python.exe"
) else if exist "venv\Scripts\python.exe" (
    set "PYTHON_EXE=venv\Scripts\python.exe"
)

echo ========================================================
echo   HSK Trainer - Tu dong cap nhat tu GitHub
echo   (Giu nguyen tien do hoc SRS va audio da tai)
echo ========================================================
echo.

"%PYTHON_EXE%" pipeline\auto_update.py --apply

echo.
pause
