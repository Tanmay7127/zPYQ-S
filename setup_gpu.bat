@echo off
setlocal
cd /d "%~dp0"
title zPYQ - Optional NVIDIA acceleration
echo Installing GPU OCR separately. Allow several GB and Internet access.
".venv\Scripts\python.exe" -I -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
    ".venv\Scripts\python.exe" -I -u gpu_setup.py
    if errorlevel 1 goto failed
    goto ready
)
py -3 -I -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
    py -3 -I -u gpu_setup.py
    if errorlevel 1 goto failed
    goto ready
)
python -I -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if errorlevel 1 (
    echo Install 64-bit Python 3.12 for Windows, then run setup_gpu.bat again.
    goto failed
)
python -I -u gpu_setup.py
if errorlevel 1 goto failed
:ready
pause
exit /b 0
:failed
echo You can still use run.bat with Tesseract.
pause
exit /b 1
