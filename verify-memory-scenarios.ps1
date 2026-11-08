$ErrorActionPreference='Stop'
. "$PSScriptRoot/test-memory-load.ps1"
$global:LoaSnapshotRoot=Join-Path $PSScriptRoot 'runtime-source'
$global:LoaReferenceTestsRoot=Join-Path $PSScriptRoot 'test-reference/tests'
Import-Module Pester -ErrorAction Stop
$config=New-PesterConfiguration
$config.TestRegistry.Enabled=$false
$config.Run.Path=Join-Path $PSScriptRoot 'scenario-tests'
$config.Run.PassThru=$true
$config.Output.Verbosity='Normal'
$result=Invoke-Pester -Configuration $config
[pscustomobject]@{Passed=$result.PassedCount;Failed=$result.FailedCount;Skipped=$result.SkippedCount;Total=$result.TotalCount;LiveTenantCalled=$false}|ConvertTo-Json|Set-Content "$PSScriptRoot/scenario-verification.json"
if($result.FailedCount -gt 0 -or $result.TotalCount -eq 0){exit 1}
