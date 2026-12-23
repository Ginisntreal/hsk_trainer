@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================================
echo   HSK Trainer - Cai dat lan dau (Setup for Friend)
echo ========================================================

if exist ".venv\Scripts\activate.bat" (
    echo [1/4] Kich hoat moi truong ao .venv...
    call ".venv\Scripts\activate.bat"
) else if exist "venv\Scripts\activate.bat" (
    echo [1/4] Kich hoat moi truong ao venv...
    call "venv\Scripts\activate.bat"
) else (
    echo [1/4] Su dung Python he thong...
)

echo.
echo [2/4] Cai dat thu vien tu requirements.txt...
python -m pip install --upgrade pip >nul 2>&1
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [LOI] Khong the cai dat thu vien. Hay kiem tra ket noi mang va Python!
    pause
    exit /b 1
)

echo.
echo [3/4] Dong bo du lieu bai hoc vao SQLite (data\hsk_trainer.db)...
python pipeline\sync_db.py
if errorlevel 1 (
    echo [LOI] Dong bo database that bai!
    pause
    exit /b 1
)

echo.
echo [4/4] Tao giong doc offline (.mp3) bang edge-tts...
python pipeline\gen_audio.py
if errorlevel 1 (
    echo [CANH BAO] Qua trinh tao audio chua hoan tat. Ban van co the hoc voi giong doc trinh duyet, hoac chay lai setup_for_friend.bat sau.
)

echo.
echo ========================================================
echo   HOAN TAT! Hay nhap dup vao start_app.bat de bat dau hoc.
echo ========================================================
pause
