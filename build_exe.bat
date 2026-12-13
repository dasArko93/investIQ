@echo off
echo Building InvestIQ.exe desktop launcher...
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --name InvestIQ --distpath . desktop_launcher.py
if %ERRORLEVEL% NEQ 0 (
    echo Build failed!
    pause
    exit /b 1
)
rmdir /s /q build 2>nul
del /q InvestIQ.spec 2>nul
echo.
echo Built InvestIQ.exe successfully!
echo Double-click InvestIQ.exe (or right-click -> Send to -> Desktop to create a shortcut).
