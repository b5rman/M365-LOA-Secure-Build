# Shared discovery and administrative publication for the runner isolation checks.
$ErrorActionPreference='Stop'
function Assert-RunnerPathUnlinked {
    param([string]$Path)
    $current=[IO.Path]::GetFullPath($Path)
    while($current){
        if(Test-Path -LiteralPath $current){
            if((Get-Item -LiteralPath $current -Force).Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Linked paths are not supported for runner isolation.'}
        }
        $parent=Split-Path -Parent $current
        if($parent -eq $current){break};$current=$parent
    }
}
function Get-RunnerProbePaths {
    param([string[]]$PrivateRoots=@('D:\M365-LOA-Secure-Build','D:\M365-LOA-v2','D:\M365-LOA-Secure','D:\M365-LOA-Colleagues'))
    $found=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach($root in $PrivateRoots){
        Assert-RunnerPathUnlinked $root
        if(-not(Test-Path -LiteralPath $root)){continue}
        $pending=[Collections.Generic.Stack[string]]::new();$pending.Push([IO.Path]::GetFullPath($root))
        while($pending.Count){
            foreach($item in Get-ChildItem -LiteralPath $pending.Pop() -Force){
                if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){
                    # Worktrees may share dependencies through directory junctions.
                    # Only accept node_modules aliases to the same protected root.
                    # Other aliases can change sensitivity (e.g. output -> data).
                    $target=$item.ResolveLinkTarget($true)
                    $boundary=[IO.Path]::GetFullPath($root).TrimEnd('\')+'\'
                    if(-not $item.PSIsContainer -or $item.Name -ne 'node_modules' -or -not $target -or $target.Name -ne 'node_modules' -or -not $target.FullName.StartsWith($boundary,[StringComparison]::OrdinalIgnoreCase)){throw 'Linked workspace entries require review; only same-root node_modules directory aliases are supported.'}
                    Assert-RunnerPathUnlinked $target.FullName
                    continue
                }
                if($item.PSIsContainer){$pending.Push($item.FullName);continue}
                if($item.FullName -like '*\licence-service\private\*' -or $item.Extension -in @('.key','.pfx','.p12','.pem','.zip','.exe','.dll','.sqlite','.db') -or $item.Name -in @('client-config.json','wrangler.jsonc','LOA-Connection.json','LOA-Engagement.json','BuildInfo.cs','payload.bin') -or $item.DirectoryName -like '*\output*'){
                    [void]$found.Add($item.FullName)
                }
            }
        }
    }
    $found | Sort-Object
}
function Publish-RunnerProbeManifest {
    param([string]$Candidate,[string]$Result,[string]$Destination)
    foreach($path in @($Candidate,$Result,$Destination)){Assert-RunnerPathUnlinked $path}
    $paths=@(Get-Content -LiteralPath $Candidate -Raw | ConvertFrom-Json)
    $verified=Get-Content -LiteralPath $Result -Raw | ConvertFrom-Json
    $hash=(Get-FileHash -LiteralPath $Candidate -Algorithm SHA256).Hash
    if($paths.Count -eq 0 -or $verified.verified -ne $true -or $verified.sid -ne 'S-1-5-20' -or $verified.probeCount -ne $paths.Count -or $verified.manifestSha256 -ne $hash){throw 'Runner isolation verification failed; the previous manifest is unchanged.'}
    [IO.File]::Move($Candidate,$Destination,$true)
}
function Invoke-RunnerProbeRefresh {
    $identity=[Security.Principal.WindowsIdentity]::GetCurrent()
    if(-not([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'Open PowerShell 7 as Administrator to refresh runner isolation.'}
    $stateRoot='C:\ProgramData\M365-LOA-Secure-Runner'
    Assert-RunnerPathUnlinked $stateRoot
    $trusted=@($identity.User.Value,'S-1-5-18','S-1-5-32-544')
    if(Test-Path -LiteralPath $stateRoot){
        $owner=(Get-Acl -LiteralPath $stateRoot).GetOwner([Security.Principal.SecurityIdentifier]).Value
        if($owner -notin $trusted){throw 'Isolation state directory has an unexpected owner; inspect it before refreshing.'}
    }else{New-Item -ItemType Directory -Path $stateRoot | Out-Null}
    $acl=[Security.AccessControl.DirectorySecurity]::new();$acl.SetAccessRuleProtection($true,$false)
    foreach($sid in $trusted){$acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new($sid),'FullControl','ContainerInherit,ObjectInherit','None','Allow'))}
    $serviceSid=[Security.Principal.SecurityIdentifier]::new('S-1-5-20')
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($serviceSid,'ReadAndExecute','ContainerInherit,ObjectInherit','None','Allow'))
    Set-Acl -LiteralPath $stateRoot -AclObject $acl
    $paths=@(Get-RunnerProbePaths)
    if($paths.Count -eq 0){throw 'No sensitive paths discovered; the previous manifest is unchanged.'}
    $stage=Join-Path $stateRoot ('stage-'+[guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null
    $taskName='LOA-Isolation-'+[guid]::NewGuid().ToString('N')
    try {
        $candidate=Join-Path $stage 'candidate.json';$result=Join-Path $stage 'result.json';$verifier=Join-Path $stage 'verify.ps1'
        ConvertTo-Json -InputObject $paths | Set-Content -LiteralPath $candidate -Encoding utf8
        Set-Content -LiteralPath $result -Value '{}' -Encoding utf8
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Test-RunnerIsolation.ps1') -Destination $verifier
        $resultAcl=Get-Acl -LiteralPath $result
        $resultAcl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new($serviceSid,'Modify','Allow'))
        Set-Acl -LiteralPath $result -AclObject $resultAcl
        $action=New-ScheduledTaskAction -Execute 'C:\Program Files\PowerShell\7\pwsh.exe' -Argument ('-NoProfile -NonInteractive -File "'+$verifier+'" -ProbeManifest "'+$candidate+'" -ResultPath "'+$result+'"')
        $principal=New-ScheduledTaskPrincipal -UserId 'S-1-5-20' -LogonType ServiceAccount
        Register-ScheduledTask -TaskName $taskName -Action $action -Principal $principal -Force | Out-Null
        Start-ScheduledTask -TaskName $taskName
        $deadline=(Get-Date).AddMinutes(3)
        do {
            Start-Sleep -Seconds 1
            $info=Get-ScheduledTaskInfo -TaskName $taskName
            $taskState=(Get-ScheduledTask -TaskName $taskName).State
        }while(($info.LastRunTime.Year -lt 2000 -or $taskState -in @('Running','Queued')) -and (Get-Date) -lt $deadline)
        if($taskState -in @('Running','Queued') -or $info.LastTaskResult -ne 0){throw 'Runner isolation verification failed; the previous manifest is unchanged. Inspect workspace permissions before retrying.'}
        $destination=Join-Path $stateRoot 'isolation-probes.json'
        Publish-RunnerProbeManifest -Candidate $candidate -Result $result -Destination $destination
        [pscustomobject]@{probeCount=$paths.Count;manifest=$destination;verified=$true}
    }finally{
        Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
        if([IO.Path]::GetFullPath($stage).StartsWith($stateRoot+'\',[StringComparison]::OrdinalIgnoreCase)){
            Remove-Item -LiteralPath $stage -Recurse -Force
        }
    }
}
Export-ModuleMember -Function Get-RunnerProbePaths,Publish-RunnerProbeManifest,Invoke-RunnerProbeRefresh
