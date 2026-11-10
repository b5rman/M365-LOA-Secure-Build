#Requires -Version 7.2
[CmdletBinding()]
param([switch]$UseExistingRunner)
$ErrorActionPreference='Stop'
Import-Module (Join-Path $PSScriptRoot 'RunnerIsolation.psm1') -Force
$result=if($UseExistingRunner){Invoke-ExistingRunnerProbeRefresh}else{Invoke-RunnerProbeRefresh}
Write-Output "Runner isolation refreshed: $($result.probeCount) sensitive paths verified for read/write denial."
Write-Output "Protected manifest: $($result.manifest)"
