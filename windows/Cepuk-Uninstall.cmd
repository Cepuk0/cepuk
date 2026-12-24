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
if not exist %PY% set "PY=py -3"
cd /d "%TEMP%"
(
  %PY% -B "%ROOT%\uninstall_runtime.py" %*
  if not defined CEPUK_NO_PAUSE pause
  exit
)
