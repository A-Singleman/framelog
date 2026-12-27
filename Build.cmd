@echo off
setlocal
cd /d "%~dp0"
call Check.cmd
if errorlevel 1 exit /b 1
set "PY=.framelog-env\Scripts\python.exe"
"%PY%" -c "import PyInstaller as p; assert p.__version__=='6.13.0'" >nul 2>&1
if errorlevel 1 (
    "%PY%" -m pip install --disable-pip-version-check --only-binary=:all: pyinstaller==6.13.0
    if errorlevel 1 exit /b 1
)
set "PYINSTALLER_CONFIG_DIR=%CD%\.framelog-env\build-cache"
set "TEMP=%CD%\.framelog-env\temp"
set "TMP=%TEMP%"
"%PY%" -B -X utf8 build_release.py %*
exit /b %errorlevel%