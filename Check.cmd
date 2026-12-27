@echo off
setlocal
cd /d "%~dp0"
call Prepare.cmd
if errorlevel 1 exit /b 1
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "TEMP=%CD%\.framelog-env\temp"
set "TMP=%TEMP%"
if not exist "%TEMP%" mkdir "%TEMP%"
set "QT_QPA_PLATFORM=offscreen"
".framelog-env\Scripts\python.exe" -B -c "import i18n,unittest;i18n._select('zh');unittest.main(module=None)" discover -v
if errorlevel 1 exit /b 1
echo FrameLog source checks passed.
exit /b 0