@echo off
rem Keep this file ASCII only: cmd.exe mis-parses non-ASCII text in batch files.
rem Installs, updates or removes the ready-made mod PAK (player mode).
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0player\install_mod.ps1" %*
if errorlevel 1 pause
exit /b
