@echo off
setlocal
cd /d "%~dp0"
title zPYQ
if not exist ".venv\Scripts\python.exe" (
    echo Preparing zPYQ for the first time...
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import sys, tkinter, pymupdf; assert sys.version_info >= (3, 10)" >nul 2>&1
if errorlevel 1 (
    echo Installing the PDF reader. This needs internet access on first launch.
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo Could not start zPYQ. Check that Python 3.10+ with Tcl/Tk is installed.
echo First launch requires internet access to install PyMuPDF.
pause
exit /b 1
