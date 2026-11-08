param([switch]$Fixture,[switch]$ReportFixture)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:DOTNET_CLI_HOME = Join-Path $PSScriptRoot 'dotnet-home'
$env:NUGET_PACKAGES = Join-Path $PSScriptRoot 'nuget-packages'
$env:NUGET_HTTP_CACHE_PATH = Join-Path $PSScriptRoot 'nuget-http'
$env:NUGET_SCRATCH = Join-Path $PSScriptRoot 'nuget-scratch'
$env:NUGET_PLUGINS_CACHE_PATH = Join-Path $PSScriptRoot 'nuget-plugins'
$env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
$env:DOTNET_SKIP_FIRST_TIME_EXPERIENCE = '1'
$env:DOTNET_GENERATE_ASPNET_CERTIFICATE = 'false'
if($Fixture -and $ReportFixture){throw 'Choose one fixture type'}
$kind = if ($Fixture) { 'fixture' } elseif($ReportFixture){'report-fixture'} else { 'release' }
if(-not $Fixture) {
    & python (Join-Path $PSScriptRoot 'prepare-memory.py')
    if($LASTEXITCODE -ne 0){throw 'Memory source preparation failed'}
}
if ($Fixture) { & python (Join-Path $PSScriptRoot 'pack.py') --fixture }
elseif($ReportFixture){& python (Join-Path $PSScriptRoot 'pack.py') --report-fixture}
else { & python (Join-Path $PSScriptRoot 'pack.py') }
if ($LASTEXITCODE -ne 0) { throw 'Payload packing failed' }
$project = if ($Fixture) { 'fixture-launcher/Launcher.csproj' } elseif($ReportFixture){'report-fixture-launcher/Launcher.csproj'} else { 'launcher/Launcher.csproj' }
$destination = if ($Fixture) { 'fixture-publish' } elseif($ReportFixture){'report-fixture-publish'} else { 'release-publish' }
& dotnet publish $project -c Release -r win-x64 -o $destination --source https://api.nuget.org/v3/index.json
if ($LASTEXITCODE -ne 0) { throw "The $kind native build failed" }
if ($Fixture) {
    & dotnet publish 'cancel-check/TestCancellation.csproj' -c Release -o 'cancel-publish' --source https://api.nuget.org/v3/index.json
    if ($LASTEXITCODE -ne 0) { throw 'Cancellation harness build failed' }
}
