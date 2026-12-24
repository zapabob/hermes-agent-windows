@echo off
setlocal
cd /d "%~dp0..\.." || exit /b 1
set "HERMES_HOME=%USERPROFILE%\.hermes"
set "HERMES_DESKTOP_HERMES_ROOT=%CD%"
set "HERMES_DESKTOP_PYTHON=%CD%\.venv-314\Scripts\python.exe"
set "HERMES_DESKTOP_CWD=%CD%"
set "HERMES_DESKTOP_REMOTE_URL="
set "HERMES_DESKTOP_REMOTE_TOKEN="
set "PYTHONUTF8=1"
set "PATH=%CD%\.venv-314\Scripts;%USERPROFILE%\.local\bin;%PATH%"
if not exist "%HERMES_DESKTOP_PYTHON%" exit /b 2
start "" "%CD%\apps\desktop\release\win-unpacked\Hermes.exe"
