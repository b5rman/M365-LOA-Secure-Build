#Requires -Version 7.2
[CmdletBinding()]
param([string]$Workspace=$PSScriptRoot,[string]$SourceRepo='D:\M365-LOA-v2')
$ErrorActionPreference='Stop'
if(-not $IsWindows){throw 'Build Manager requires Windows.'}
$info=[Diagnostics.ProcessStartInfo]::new()
$info.FileName=Join-Path $PSHOME 'pwsh.exe'
$info.Environment['PATH']=$PSHOME+[IO.Path]::PathSeparator+$env:PATH
$info.UseShellExecute=$false;$info.CreateNoWindow=$true;$info.WindowStyle='Normal'
foreach($arg in @('-NoProfile','-STA','-File',(Join-Path $PSScriptRoot 'builder/BuildManager.ps1'),'-Workspace',[IO.Path]::GetFullPath($Workspace),'-SourceRepo',[IO.Path]::GetFullPath($SourceRepo))){$info.ArgumentList.Add($arg)}
[void][Diagnostics.Process]::Start($info)
