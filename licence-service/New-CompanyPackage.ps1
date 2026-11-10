#Requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$Company,
    [string]$LicenceId,
    [string]$ReleaseZip,
    [string]$ReleaseRoot,
    [string]$ExpiresAt
)
$ErrorActionPreference='Stop'
$packageArguments=@((Join-Path $PSScriptRoot 'package-company.mjs'),'--company',$Company)
if($LicenceId){$packageArguments+=@('--licence-id',$LicenceId)}
if($ReleaseRoot){$packageArguments+=@('--release-root',$ReleaseRoot)}
if($ReleaseZip){$packageArguments+=@('--release-zip',$ReleaseZip)}
if($ExpiresAt){$packageArguments+=@('--expires-at',$ExpiresAt)}
& node @packageArguments
if($LASTEXITCODE -ne 0){throw 'Company packaging failed. Read the message above; no completed company ZIP was announced.'}
