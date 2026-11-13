# Recreate the project virtual environment on this machine.
# A .venv copied from another computer is not portable: its launcher points at
# that computer's Python. Run from the repository root:
#   powershell -ExecutionPolicy Bypass -File scripts/bootstrap_env.ps1          # exact pinned lock
#   powershell -ExecutionPolicy Bypass -File scripts/bootstrap_env.ps1 -Direct  # direct pins only (requirements-dev.txt -> requirements.txt + pytest)
param([switch]$Direct)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
py -3.12 -m venv --clear .venv
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 (py launcher) is required.' }
$requirements = if ($Direct) { 'requirements-dev.txt' } else { 'requirements-lock.txt' }
.\.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r $requirements
if ($LASTEXITCODE -ne 0) { throw "Installing $requirements failed." }
.\.venv\Scripts\python.exe -m pip check
if ($LASTEXITCODE -ne 0) { throw 'pip check reported broken requirements.' }
Write-Host 'Environment ready. Verify with: .\.venv\Scripts\python.exe -m pytest -q'
