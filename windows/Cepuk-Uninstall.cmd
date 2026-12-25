@echo off
REM Removes Cepuk from this computer: by a double click or from Settings, Apps, Cepuk.
REM Everything is asked and done by uninstall_runtime.py, which needs no running server.
REM This file is among those that go. So it leaves the folder first, and the rest stands in ONE
REM block, which cmd reads as a whole before it runs it.
setlocal
chcp 65001 >nul
REM A window of PowerShell 7 hands on a list of modules that hides those of Windows itself.
set "PSModulePath="
set "PYTHONUTF8=1"
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
set PY="%ROOT%\.venv\Scripts\python.exe"
if exist %PY% goto remove
REM An installation that was refused or never finished leaves neither a Python nor data.
if not exist "%ROOT%\Cepuk\" goto nothing
set "PY=py -3"
py -3 -c "" >nul 2>nul
if errorlevel 1 goto repair
:remove
cd /d "%TEMP%"
(
  %PY% -B "%ROOT%\uninstall_runtime.py" %*
  if not defined CEPUK_NO_PAUSE pause
  exit
)
:nothing
echo Cepuk is not installed here, there is nothing to remove. You can simply delete this folder.
echo Cepuk ist hier nicht installiert. Dieser Ordner kann einfach in den Papierkorb.
if not defined CEPUK_NO_PAUSE pause
exit /b 0
:repair
echo Cepuk's own Python is missing. Please start Cepuk-Setup.cmd first, it repairs Cepuk, and then remove it.
echo Das Python von Cepuk fehlt. Bitte zuerst Cepuk-Setup.cmd starten, dann entfernen.
if not defined CEPUK_NO_PAUSE pause
exit /b 1
