@echo off
setlocal
cd /d "%~dp0"
title zPYQ - Optional NVIDIA acceleration
echo Installing GPU OCR in a separate environment. Allow several GB and Internet access.
if exist ".gpu\verified" del ".gpu\verified"
if exist ".gpu\Scripts\python.exe" goto packages
where py >nul 2>&1
if errorlevel 1 (
    python -m venv .gpu
) else (
    py -3.12 -m venv .gpu 2>nul || py -3.11 -m venv .gpu 2>nul || py -3 -m venv .gpu
)
if errorlevel 1 goto failed
:packages
set "PY=.gpu\Scripts\python.exe"
"%PY%" -m pip install paddlepaddle-gpu==3.2.2 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/
if errorlevel 1 goto failed
"%PY%" -m pip install "paddleocr>=3.2,<3.3" "paddlex[ocr]>=3.2,<3.3"
if errorlevel 1 goto failed
echo Downloading mobile models and testing your NVIDIA GPU...
"%PY%" organizer\gpu_worker.py --check
if errorlevel 1 goto failed
echo verified>".gpu\verified"
echo Ready. Restart run.bat and enable OCR in Settings.
pause
exit /b 0
:failed
echo GPU setup failed. Use 64-bit Python 3.11 or 3.12 and an updated NVIDIA driver.
echo You can still use run.bat with Tesseract.
pause
exit /b 1
