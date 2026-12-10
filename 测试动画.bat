@echo off
cd /d "%~dp0"
python -X utf8 "src\tools\anim_test.py"
if errorlevel 1 pause
