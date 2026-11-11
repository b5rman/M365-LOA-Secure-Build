#Requires -Version 7.2
param([Parameter(Mandatory)][string]$Path)
$ErrorActionPreference='Stop'
$target=[IO.Path]::GetFullPath($Path)
$current=$target
while($current){
    if((Test-Path -LiteralPath $current) -and ((Get-Item -LiteralPath $current -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'Linked private state paths are not supported.'}
    $current=[IO.Path]::GetDirectoryName($current)
}
[IO.Directory]::CreateDirectory($target) | Out-Null
$acl=[Security.AccessControl.DirectorySecurity]::new()
$acl.SetAccessRuleProtection($true,$false)
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User
$acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
[IO.FileSystemAclExtensions]::SetAccessControl([IO.DirectoryInfo]::new($target),$acl)
