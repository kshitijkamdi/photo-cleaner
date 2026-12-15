@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo Python environment missing. Follow the installation steps in README.md.
    popd
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m cleaner
set "result=%errorlevel%"
popd
pause
exit /b %result%
