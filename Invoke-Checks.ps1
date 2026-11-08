#Requires -Version 7.2
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
python -B (Join-Path $PSScriptRoot 'scripts/run_checks.py')
if ($LASTEXITCODE -ne 0) { throw "Secure checks failed (exit $LASTEXITCODE). See the printed summary and logs." }
