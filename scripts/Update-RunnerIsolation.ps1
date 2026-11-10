#Requires -Version 7.2
#Requires -RunAsAdministrator
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
Import-Module (Join-Path $PSScriptRoot 'RunnerIsolation.psm1') -Force
$result=Invoke-RunnerProbeRefresh
Write-Output "Runner isolation refreshed: $($result.probeCount) sensitive paths verified for read/write denial."
Write-Output "Protected manifest: $($result.manifest)"
