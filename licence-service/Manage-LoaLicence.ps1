#Requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Issue','List','Revoke','Reactivate','SetExpiry','Delete')][string]$Action,
    [string]$Name,
    [string]$LicenceId,
    [string]$ExpiresAt,
    [switch]$NoExpiry,
    [switch]$ConfirmDelete,
    [switch]$IncludeDeleted
)
$ErrorActionPreference='Stop'
if($NoExpiry -and $Action -ne 'SetExpiry'){throw '-NoExpiry is only supported with SetExpiry'}
if($ConfirmDelete -and $Action -ne 'Delete'){throw '-ConfirmDelete is only supported with Delete'}
if($IncludeDeleted -and $Action -ne 'List'){throw '-IncludeDeleted is only supported with List'}
$verb=if($Action -eq 'SetExpiry'){'set-expiry'}else{$Action.ToLowerInvariant()}
$commandArguments=@((Join-Path $PSScriptRoot 'admin.mjs'),$verb)
switch($Action){
    'Issue' {if(-not $Name){throw '-Name is required for Issue'}; if($LicenceId){throw 'Issue does not accept -LicenceId'}; $commandArguments+=$Name; if($ExpiresAt){$commandArguments+=$ExpiresAt}}
    'List' {if($Name -or $LicenceId -or $ExpiresAt){throw 'List accepts only optional -IncludeDeleted'};if($IncludeDeleted){$commandArguments+='--include-deleted'}}
    'SetExpiry' {if(-not $LicenceId){throw '-LicenceId is required'};if($Name -or ([bool]$ExpiresAt -eq [bool]$NoExpiry)){throw 'SetExpiry requires exactly one of -ExpiresAt or -NoExpiry and does not accept -Name'};$commandArguments+=$LicenceId;$commandArguments+= $(if($NoExpiry){'--no-expiry'}else{$ExpiresAt})}
    'Delete' {if(-not $LicenceId -or -not $ConfirmDelete){throw 'Delete requires -LicenceId and -ConfirmDelete; revoke the key first'};if($Name -or $ExpiresAt){throw 'Delete does not accept -Name or -ExpiresAt'};$commandArguments+=@($LicenceId,'--confirm-delete')}
    default {if(-not $LicenceId){throw '-LicenceId is required'}; if($Name -or $ExpiresAt){throw 'Revoke/Reactivate take only -LicenceId'}; $commandArguments+=$LicenceId}
}
& node @commandArguments
if($LASTEXITCODE -ne 0){throw 'Licence command failed. Check the message above; use List (or List -IncludeDeleted) to check current state before retrying.'}
