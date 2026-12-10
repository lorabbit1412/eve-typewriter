@echo off
cd /d "%~dp0"

echo === 打包伊薇打字机 ===
echo.

python -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
  echo PyInstaller not found. Install it first:
  echo   python -m pip install pyinstaller -i https://pypi.tuna.tsinghua.edu.cn/simple
  pause
  exit /b 1
)

echo Cleaning old build...
if exist build rmdir /s /q build

echo Building (a few minutes, do not close this window)...
python -m PyInstaller --noconfirm --clean --onefile --noconsole ^
  --name "伊薇打字机" ^
  --distpath output ^
  --add-data "data\words_common.txt;data" ^
  --add-data "data\quotes_short.txt;data" ^
  --add-data "data\quotes_long.txt;data" ^
  --add-data "data\actor;data\actor" ^
  --add-data "data\tray.png;data" ^
  --add-data "src\ui\style.qss;ui" ^
  --collect-all comtypes ^
  --collect-all uiautomation ^
  --collect-all pypinyin ^
  --exclude-module PySide6.QtNetwork ^
  --exclude-module PySide6.QtQml ^
  --exclude-module PySide6.QtQuick ^
  --exclude-module PySide6.QtMultimedia ^
  --exclude-module PySide6.QtWebEngineCore ^
  --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module tkinter ^
  --exclude-module unittest ^
  src\main.py

echo.
if exist "output\伊薇打字机.exe" (
  echo Done: output\伊薇打字机.exe
  for %%A in ("output\伊薇打字机.exe") do echo Size: %%~zA bytes
) else (
  echo Build failed, check the log above
)
pause
