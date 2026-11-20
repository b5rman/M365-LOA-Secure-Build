#Requires -Version 7.2
[CmdletBinding()]
param([switch]$UseExistingRunner,[string[]]$AdditionalRoot)
if($UseExistingRunner -and $AdditionalRoot){throw 'Adding a protected root requires the administrator refresh.'}
$ErrorActionPreference='Stop'
Import-Module (Join-Path $PSScriptRoot 'RunnerIsolation.psm1') -Force
$result=if($UseExistingRunner){Invoke-ExistingRunnerProbeRefresh}else{Invoke-RunnerProbeRefresh -AdditionalRoot $AdditionalRoot}
Write-Output "Runner isolation refreshed: $($result.probeCount) sensitive paths verified for read/write denial."
Write-Output "Protected manifest: $($result.manifest)"
