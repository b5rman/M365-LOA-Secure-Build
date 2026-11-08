# Developed entirely by Bruno Vijverman.
#Requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$SourceRef,
    [string]$SourceRepo = 'D:\M365-LOA-v2',
    [string]$Version,
    [string]$ReleaseRoot
)
$ErrorActionPreference = 'Stop'
$releaseArguments = @((Join-Path $PSScriptRoot 'secure_release.py'), '--source-ref', $SourceRef, '--source-repo', $SourceRepo)
if ($Version) { $releaseArguments += @('--version', $Version) }
if ($ReleaseRoot) { $releaseArguments += @('--release-root', $ReleaseRoot) }
& python @releaseArguments
if ($LASTEXITCODE -ne 0) { throw "Secure release failed (exit $LASTEXITCODE). See the step log printed above." }
