@echo off
setlocal
cd /d "%~dp0"
set "PY=.framelog-env\Scripts\python.exe"
if exist "%PY%" goto deps
echo FrameLog - local setup
echo Checking for 64-bit Python 3.10 to 3.13...
for %%V in (3.12 3.13 3.11 3.10) do (
    py -%%V -c "import sys;sys.exit(sys.maxsize<2**32)" >nul 2>&1
    if not errorlevel 1 (
        py -%%V -m venv .framelog-env
        if errorlevel 1 exit /b 1
        goto deps
    )
)
python -c "import sys;sys.exit(not (sys.maxsize>2**32 and (3,10)<=sys.version_info[:2]<=(3,13)))" >nul 2>&1
if errorlevel 1 goto missing
python -m venv .framelog-env
if errorlevel 1 exit /b 1
:deps
"%PY%" -c "import PySide6, numpy; from PySide6 import QtWidgets,QtGui; assert PySide6.__version__=='6.8.3' and numpy.__version__=='2.2.4'" >nul 2>&1
if not errorlevel 1 exit /b 0
echo Installing Qt and NumPy into the project environment. First run needs internet.
"%PY%" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt
if errorlevel 1 exit /b 1
exit /b 0
:missing
echo Python 3.10-3.13 x64 required. Get Python 3.12 x64 from https://www.python.org/downloads/windows/
echo Include the Python launcher and pip, then open Start.cmd again.
exit /b 1
