@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
title Ung dung phan tich phan hoi sinh vien

where python >nul 2>nul
if errorlevel 1 (
  echo [LOI] Chua cai Python. Tai tai https://www.python.org/downloads/ va tich "Add python.exe to PATH" khi cai.
  pause & exit /b
)

if not exist "models\svm_cam_xuc.joblib" if not exist "models\phobert_cam_xuc\config.json" (
  echo [LOI] Thu muc models chua co mo hinh cam xuc.
  echo       Chep svm_cam_xuc.joblib hoac thu muc phobert_cam_xuc tu Google Drive vao: %cd%\models
  pause & exit /b
)
if not exist "models\svm_chu_de.joblib" if not exist "models\phobert_chu_de\config.json" (
  echo [LOI] Thu muc models chua co mo hinh chu de.
  echo       Chep svm_chu_de.joblib hoac thu muc phobert_chu_de tu Google Drive vao: %cd%\models
  pause & exit /b
)

if not exist ".venv\Scripts\python.exe" (
  echo === Lan dau chay: tao moi truong va cai thu vien, mat khoang 5-10 phut ===
  python -m venv .venv
  call .venv\Scripts\activate.bat
  python -m pip install --upgrade pip
  pip install torch --index-url https://download.pytorch.org/whl/cpu
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate.bat
)

echo.
echo === Dang khoi dong. Trinh duyet se tu mo http://127.0.0.1:8000 ===
echo === Muon tat ung dung: dong cua so nay hoac bam Ctrl+C ===
start "" cmd /c "timeout /t 8 >nul & start http://127.0.0.1:8000"
uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
