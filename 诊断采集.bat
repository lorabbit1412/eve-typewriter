@echo off
cd /d "%~dp0"
echo Collecting UIA diagnostics for 45 seconds...
echo.
echo Switch to the target app (DSH / Notepad / QQ) and type normally.
echo Log will be written to: 采集诊断.log
echo.
python -X utf8 "诊断采集.py"
pause
