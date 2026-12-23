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

if not exist "data\hsk_trainer.db" (
    echo [HSK Trainer] Dang khoi tao du lieu bai hoc lan dau...
    "%PYTHON_EXE%" pipeline\sync_db.py
)

echo ========================================================
echo   HSK Trainer - Dang khoi dong tai http://127.0.0.1:8000
echo   (Giu cua so nay mo trong khi hoc, dong de tat app)
echo ========================================================

start "" /b cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000"
"%PYTHON_EXE%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
