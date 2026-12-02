@echo off
setlocal
if exist "%~dp0..\backend\.venv\Scripts\python.exe" (
    "%~dp0..\backend\.venv\Scripts\python.exe" -B "%~dp0observe.py" %*
) else (
    echo Python setup: py -3.13 -m venv "%~dp0..\backend\.venv"
    echo Then run: "%~dp0..\backend\.venv\Scripts\python.exe" -m pip install -r "%~dp0..\backend\requirements.txt"
    exit /b 1
)
exit /b %errorlevel%
