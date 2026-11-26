@echo off
rem Daily run for the portfolio market agent (used by Windows Task Scheduler).
cd /d "%~dp0"
if not exist reports mkdir reports
echo ===== %DATE% %TIME% ===== >> reports\run.log
"C:\Users\victo\AppData\Local\Programs\Python\Python313\python.exe" run.py >> reports\run.log 2>&1
echo exit code %ERRORLEVEL% >> reports\run.log
