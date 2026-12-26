@echo off
REM Installs Cepuk on Windows: double-click me. The work is done by setup.ps1 beside me.
setlocal
for /f "tokens=2 delims=:." %%a in ('chcp') do set "OLD_PAGE=%%a"
chcp 65001 >nul
REM A window of PowerShell 7 hands on a list of modules that hides those of Windows itself.
set "PSModulePath="
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
set "CODE=%ERRORLEVEL%"
REM Keep the window open: the person wants to read how it went. In the code page above
REM Windows may say "press any key" in English instead of its own language.
chcp %OLD_PAGE% >nul
if not defined CEPUK_NO_PAUSE pause
exit /b %CODE%
