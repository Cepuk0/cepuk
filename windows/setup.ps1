#requires -Version 5
# Installs Cepuk on Windows. A person double-clicks Cepuk-Setup.cmd, which starts this file.
#
# It only gives the folder a Python of its own (.python and .venv, nothing outside) and starts
# install_script_runtime.py, which does everything else.
# Options are handed on: --try-anyway, --no-browser, --language ru|de|en.
# The texts stay in ASCII here: Windows PowerShell 5 reads a file without a mark in the old code page.

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # the progress bar makes a download many times slower
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$env:PYTHONUTF8 = "1"
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

$UvVersion = "0.13.13"
$UvSite = "https://github.com/astral-sh/uv/releases/download/$UvVersion"
$PythonVersion = "3.12"
$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $Root ".venv"
$OwnPython = Join-Path $Root ".python"
$VenvPython = Join-Path $Venv "Scripts\python.exe"

# A program that writes to its error output must not end this script: only its exit code counts.
function Invoke-Quietly([string]$Program, [string[]]$Arguments) {
    $ErrorActionPreference = "Continue"
    try { & $Program @Arguments 2>&1 | Out-Null; return ($LASTEXITCODE -eq 0) } catch { return $false }
}

function Test-Venv {
    if (-not (Test-Path -LiteralPath $VenvPython)) { return $false }
    if (-not (Invoke-Quietly $VenvPython @("-c", "import sys; sys.exit(sys.version_info < (3, 12))"))) { return $false }
    return (Invoke-Quietly $VenvPython @("-m", "pip", "--version"))
}

function Remove-OwnPython {
    foreach ($folder in @($Venv, $OwnPython)) {
        if (Test-Path -LiteralPath $folder) { Remove-Item -LiteralPath $folder -Recurse -Force }
    }
}

function New-Venv {
    if ($env:CEPUK_PYTHON) {
        if (-not (Invoke-Quietly $env:CEPUK_PYTHON @("-m", "venv", $Venv))) { throw "CEPUK_PYTHON does not work" }
        return
    }
    $target = "x86_64-pc-windows-msvc"
    $sum = "b656d0fee47bfac6d2656743c74131b248aaadcfa7359fa0b0c05b07d8ed576a"
    if ("$env:PROCESSOR_ARCHITECTURE $env:PROCESSOR_ARCHITEW6432" -match "ARM64") {
        $target = "aarch64-pc-windows-msvc"
        $sum = "c01879cbb34ff21add63abe9a3ff44ce164eebf630b559b9a0fc3776604a86b9"
    }
    $work = Join-Path ([IO.Path]::GetTempPath()) ("cepuk-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $work | Out-Null
    try {
        $archive = Join-Path $work "uv.zip"
        Invoke-WebRequest -UseBasicParsing -Uri "$UvSite/uv-$target.zip" -OutFile $archive
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $sum) { throw "the downloaded file is damaged" }
        Expand-Archive -LiteralPath $archive -DestinationPath $work
        $env:UV_PYTHON_INSTALL_DIR = $OwnPython
        $env:UV_PYTHON_PREFERENCE = "only-managed"
        $env:UV_PYTHON_INSTALL_BIN = "0"
        $env:UV_PYTHON_INSTALL_REGISTRY = "0"
        $env:UV_NO_CONFIG = "1"
        $env:UV_CACHE_DIR = Join-Path $work "cache"
        $made = Invoke-Quietly (Join-Path $work "uv.exe") @("venv", "--python", $PythonVersion, "--seed", $Venv)
        if (-not $made) { throw "uv could not prepare Python $PythonVersion" }
    } finally {
        Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
        Get-ChildItem Env:UV_* | Remove-Item
    }
}

$language = (Get-UICulture).TwoLetterISOLanguageName
$madeVenv = $false
if (-not (Test-Venv)) {
    if ($language -eq "de") { Write-Host "Python wird in diesem Ordner vorbereitet..." }
    else { Write-Host "Preparing Python inside this folder..." }
    $madeVenv = $true
    try {
        Remove-OwnPython
        New-Venv
        if (-not (Test-Venv)) { throw "Python does not start" }
    } catch {
        Write-Host "! $_"
        if ($language -eq "de") { Write-Host "Python konnte nicht vorbereitet werden. Ist der Computer online? Dann bitte Cepuk-Setup.cmd noch einmal starten." }
        else { Write-Host "Python could not be prepared. Is the computer online? Then please start Cepuk-Setup.cmd again." }
        try { Remove-OwnPython } catch { }
        exit 1
    }
}

$ErrorActionPreference = "Continue"
& $VenvPython (Join-Path $Root "install_script_runtime.py") @args
$code = $LASTEXITCODE
# 3: this computer is not suitable. Then nothing of the attempt stays behind.
if ($code -eq 3 -and $madeVenv) {
    Remove-OwnPython
    Remove-Item -LiteralPath (Join-Path $Root "__pycache__") -Recurse -Force -ErrorAction SilentlyContinue
}
exit $code
