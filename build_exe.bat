@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run setup.bat first.
    pause
    exit /b 1
)
echo Installing optional executable packager...
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6,<7"
if errorlevel 1 goto failed
echo Building the Windows folder-based executable...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --name PYQVault --collect-all pymupdf app.py
if errorlevel 1 goto failed
echo.
echo Built dist\PYQVault\PYQVault.exe
echo Keep all files in the PYQVault folder together. Test on a disposable PDF collection first.
echo Tesseract must still be installed separately if needed.
pause
exit /b 0
:failed
echo Build failed. You can still use run.bat.
pause
exit /b 1
