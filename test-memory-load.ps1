param([string]$RuntimeRoot = (Join-Path $PSScriptRoot 'memory-test-runtime'))
$ErrorActionPreference='Stop'
if (-not (Test-Path -LiteralPath "$PSScriptRoot/memory-loader.ps1")) { throw 'FAIL: memory loader is not implemented' }
$files=@{}
foreach($file in Get-ChildItem "$PSScriptRoot/memory-source" -Recurse -File) {
    $name=[IO.Path]::GetRelativePath("$PSScriptRoot/memory-source",$file.FullName).Replace('\','/')
    $files[$name]=[IO.File]::ReadAllBytes($file.FullName)
}
[IO.Directory]::CreateDirectory($RuntimeRoot) | Out-Null
foreach($name in $files.Keys | Where-Object {$_ -notmatch '\.ps(m|d)?1$'}) {
    $path=Join-Path $RuntimeRoot $name
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path))|Out-Null
    [IO.File]::WriteAllBytes($path,$files[$name])
}
. "$PSScriptRoot/memory-loader.ps1" -Files $files -RuntimeRoot $RuntimeRoot
foreach($name in @('Helpers','ScenarioEngine','UserContext','OutputWriter','ExcelWriter','SummaryEngine')) {
    Import-LoaMemoryModule "modules/$name.psm1"
}
$scenarios=@(Import-Scenarios -Path (Join-Path $RuntimeRoot 'scenarios'))
if($scenarios.Count -ne 71) {throw "FAIL: expected 71 scenarios, got $($scenarios.Count)"}
$assertTypes=[scriptblock]::Create('$context=[UserContext]::new(); $context.UPN="synthetic@example.invalid"; $rec=[Recommendation]::new(); if($context.UPN -ne "synthetic@example.invalid" -or $null -eq $rec.Metadata) {throw "Class contract failed"}')
& $assertTypes
$sku=Initialize-SkuData -ScriptRoot $RuntimeRoot
if($sku.MonthlyPrices.Count -lt 1) {throw 'FAIL: reference data could not be loaded'}
$sourceOnDisk=@(Get-ChildItem $RuntimeRoot -Recurse -File | Where-Object Extension -In '.ps1','.psm1','.psd1')
if($sourceOnDisk.Count) {throw 'FAIL: readable scripts were written to runtime folder'}
Write-Output ('PASS: '+$scenarios.Count+' scenarios, shared classes, modules and reference data loaded without script extraction')
