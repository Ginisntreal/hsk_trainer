@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================================
echo   HSK Trainer - Cap nhat bai hoc & tinh nang moi
echo ========================================================

if exist ".venv\Scripts\activate.bat" (
    call ".venv\Scripts\activate.bat"
) else if exist "venv\Scripts\activate.bat" (
    call "venv\Scripts\activate.bat"
)

echo [1/4] Tai ban cap nhat moi nhat tu Git (git pull)...
git pull
if errorlevel 1 (
    echo [LOI] git pull that bai. Hay kiem tra ket noi mang hoac trang thai Git.
    pause
    exit /b 1
)

echo.
echo [2/4] Cap nhat thu vien (requirements.txt)...
python -m pip install -r requirements.txt --quiet

echo.
echo [3/4] Dong bo bai hoc moi vao database (giu nguyen tien do SRS)...
python pipeline\sync_db.py
if errorlevel 1 (
    echo [LOI] Dong bo database that bai!
    pause
    exit /b 1
)

echo.
echo [4/4] Tao bo sung giong doc offline (.mp3) cho cac tu/bai moi...
python pipeline\gen_audio.py

echo.
echo ========================================================
echo   CAP NHAT HOAN TAT! Tien do SRS cua ban duoc giu nguyen.
echo   Nhap dup vao start_app.bat de tiep tuc hoc.
echo ========================================================
pause
