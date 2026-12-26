@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo   PYQ Vault - Install Python dependencies
echo ============================================
if exist ".venv\Scripts\python.exe" goto install
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -m venv .venv
) else (
    python -m venv .venv
)
if errorlevel 1 goto failed
:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "import tkinter, fitz, openpyxl; print('Dependencies are ready.')"
if errorlevel 1 goto failed
echo.
echo Setup complete. Double-click run.bat to launch.
echo Optional: install Tesseract OCR for image-only PDFs.
pause
exit /b 0
:failed
echo.
echo Setup failed. Install Python 3.10 or newer with Tcl/Tk, and retry with Internet access.
pause
exit /b 1
