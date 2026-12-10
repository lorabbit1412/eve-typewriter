@echo off
cd /d "%~dp0"

echo ============================================
echo   Save windows and restart
echo ============================================
echo.
echo This will:
echo   1. Save all current window positions
echo   2. Register an auto-restore task
echo   3. Restart the computer in 10 seconds
echo.
echo After login, windows will be restored automatically.
echo.
pause

echo.
echo [1/3] Saving window positions...
python -X utf8 "´°¿Ú¿ìÕÕ.py" save
if errorlevel 1 (
  echo Save failed, abort.
  pause
  exit /b 1
)

echo.
echo [2/3] Registering restore task...
schtasks /create /tn "EvieWindowRestore" /tr "\"%~dp0»Ö¸´´°¿Ú.bat\"" /sc onlogon /rl highest /f
if errorlevel 1 (
  echo Task creation failed, abort.
  pause
  exit /b 1
)

echo.
echo [3/3] Restarting in 10 seconds (run 'shutdown /a' to cancel)...
shutdown /r /t 10 /c "Restoring windows after reboot"
