@echo off
setlocal
cd /d "%~dp0"
call Prepare.cmd
if errorlevel 1 exit /b 1
".framelog-env\Scripts\python.exe" -B -X utf8 framelog.py %*
exit /b %errorlevel%