@echo off
chcp 65001 >nul
cd /d "%~dp0"

if exist ".venv\Scripts\activate.bat" (
    echo [HSK Trainer] Activating .venv...
    call ".venv\Scripts\activate.bat"
) else if exist "venv\Scripts\activate.bat" (
    echo [HSK Trainer] Activating venv...
    call "venv\Scripts\activate.bat"
)

if not exist "data\hsk_trainer.db" (
    echo [HSK Trainer] Database not found. Seeding sample Lesson 1...
    python pipeline\seed_sample.py
)

echo [HSK Trainer] Starting server at http://127.0.0.1:8000 ...
start "" /b cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
pause
