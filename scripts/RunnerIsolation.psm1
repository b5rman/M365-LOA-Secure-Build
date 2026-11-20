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
function Get-RunnerDefaultRoots {
    @('D:\M365-LOA-Secure-Build','D:\M365-LOA-v2','D:\M365-LOA-Secure','D:\M365-LOA-Colleagues')
}
function Resolve-RunnerAdditionalRoot {
    param([string]$Path,[switch]$VerifyDirectory)
    if($Path -notmatch '^[A-Za-z]:[\\/]' -or $Path.Substring(2) -match '[:~*?"<>|]' -or $Path -match '[ .]([\\/]|$)'){
        throw 'Supply a full, unambiguous local directory path.'
    }
    $full=[IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetFullPath($Path))
    if($full -eq [IO.Path]::GetPathRoot($full)){throw 'Cannot protect a drive root.'}
    foreach($excluded in @('C:\Windows','C:\GitHub-Runners','C:\ProgramData',$env:SystemRoot,$env:ProgramData,$env:ProgramFiles,${env:ProgramFiles(x86)},$PSHOME,'C:\Program Files','C:\Program Files (x86)','C:\Python314')){
        if($excluded -and ($full -eq $excluded -or $full.StartsWith($excluded+'\',[StringComparison]::OrdinalIgnoreCase) -or $excluded.StartsWith($full+'\',[StringComparison]::OrdinalIgnoreCase))){
            throw 'Cannot protect a system or runner directory.'
        }
    }
    if($VerifyDirectory){
        Assert-RunnerPathUnlinked $full
        if(-not (Get-Item -LiteralPath $full -Force -ErrorAction Stop).PSIsContainer){throw 'Expected an existing directory.'}
    }
    $full
}
function Get-RunnerProtectedRoots {
    param([string]$StateRoot,[switch]$VerifyDirectories)
    Get-RunnerDefaultRoots
    $path=Join-Path $StateRoot 'private-roots.json'
    Assert-RunnerPathUnlinked $path
    try {$json=[IO.File]::ReadAllText($path)}
    catch [IO.FileNotFoundException] {
        if(Test-Path -LiteralPath (Join-Path $StateRoot 'private-roots-established')){throw 'Protected root list is missing. Restore it before refreshing.'}
        return
    }
    catch [IO.DirectoryNotFoundException] {return}
    $extra=ConvertFrom-Json -InputObject $json -NoEnumerate -ErrorAction Stop
    if($extra -isnot [array]){throw 'Invalid protected roots list.'}
    foreach($entry in $extra){
        if($entry -isnot [string]){throw 'Invalid protected root entry.'}
        Resolve-RunnerAdditionalRoot $entry -VerifyDirectory:$VerifyDirectories
    }
}
function Add-RunnerPrivateRootDenial {
    param([string[]]$PrivateRoots)
    $sid=[Security.Principal.SecurityIdentifier]::new('S-1-5-20')
    $inherit=[Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'
    $rule=[Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl',$inherit,'None','Deny')
    foreach($path in $PrivateRoots){
        Assert-RunnerPathUnlinked $path
        if($path -in (Get-RunnerDefaultRoots) -and -not(Test-Path -LiteralPath $path)){continue}
        $acl=Get-Acl -LiteralPath $path -ErrorAction Stop
        $match=$acl.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]) | Where-Object {
            $_.IdentityReference -eq $sid -and $_.AccessControlType -eq 'Deny' -and
            $_.FileSystemRights -eq $rule.FileSystemRights -and $_.InheritanceFlags -eq $inherit -and $_.PropagationFlags -eq 'None'
        }
        if(-not $match){
            $acl.AddAccessRule($rule)
            Set-Acl -LiteralPath $path -AclObject $acl -ErrorAction Stop
        }
    }
}
function Update-RunnerProtectedRoots {
    # Caller owns the refresh lock and has already validated the state directory.
    param([string]$StateRoot,[string[]]$AdditionalRoot)
    $roots=@(Get-RunnerProtectedRoots $StateRoot -VerifyDirectories)
    $changed=$false
    foreach($path in $AdditionalRoot){
        $full=Resolve-RunnerAdditionalRoot $path -VerifyDirectory
        if($full -notin $roots){$roots+=$full;$changed=$true}
    }
    if($changed){
        $extra=@($roots|Where-Object {$_ -notin (Get-RunnerDefaultRoots)})
        $tmp=Join-Path $StateRoot ('private-roots-'+[guid]::NewGuid().ToString('N')+'.tmp')
        try {
            [IO.File]::WriteAllText($tmp,(ConvertTo-Json -InputObject $extra))
            $pending=Join-Path $StateRoot 'root-change.pending'
            Assert-RunnerPathUnlinked $pending
            [IO.File]::WriteAllText($pending,'Root list requires verification')
            [IO.File]::Move($tmp,(Join-Path $StateRoot 'private-roots.json'),$true)
        }finally{if([IO.File]::Exists($tmp)){[IO.File]::Delete($tmp)}}
    }
    if(Test-Path -LiteralPath (Join-Path $StateRoot 'private-roots.json')){
        [IO.File]::WriteAllText((Join-Path $StateRoot 'private-roots-established'),'1')
    }
    $roots
}
function Get-RunnerProbePaths {
    param([string[]]$PrivateRoots=(Get-RunnerDefaultRoots))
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
function Initialize-RunnerProbeState {
    param([string]$StateRoot='C:\ProgramData\M365-LOA-Secure-Runner')
    $identity=[Security.Principal.WindowsIdentity]::GetCurrent()
    if($identity.User.Value -eq 'S-1-5-20'){throw 'Run preparation from the maintainer account, not Network Service.'}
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
    [IO.FileSystemAclExtensions]::SetAccessControl([IO.DirectoryInfo]::new($stateRoot),$acl)
    return $stateRoot
}
function Assert-RunnerRefreshReady {
    param([string]$StateRoot='C:\ProgramData\M365-LOA-Secure-Runner' )
    if((Test-Path -LiteralPath (Join-Path $StateRoot 'root-change.pending'))){
        throw 'Protected root verification is incomplete. Refresh runner isolation.'
    }
    if(Test-Path -LiteralPath (Join-Path $StateRoot 'refresh.pending')){throw 'Runner isolation refresh is incomplete. Complete a successful refresh before running normal checks.'}
}
function Get-RunnerActiveManifest {
    param([string]$StateRoot='C:\ProgramData\M365-LOA-Secure-Runner',[string]$LegacyPath='C:\GitHub-Runners\M365-LOA-Secure-Build\isolation-probes.json')
    Assert-RunnerRefreshReady -StateRoot $StateRoot
    $active=Join-Path $StateRoot 'isolation-probes.json'
    $established=Join-Path $StateRoot 'manifest-established'
    foreach($path in @($active,$established)){Assert-RunnerPathUnlinked $path}
    if(Test-Path -LiteralPath $active -PathType Leaf){return $active}
    if(Test-Path -LiteralPath $established){throw 'The protected manifest is missing after migration. Complete a successful refresh; legacy fallback is disabled.'}
    Assert-RunnerPathUnlinked $LegacyPath
    if(-not(Test-Path -LiteralPath $LegacyPath -PathType Leaf)){throw 'No runner isolation manifest is available. Complete a successful refresh.'}
    Write-Warning 'Using the legacy runner probe list. Run scripts/Update-RunnerIsolation.ps1 with -UseExistingRunner to migrate it without an administrator prompt.'
    return $LegacyPath
}
function Get-RunnerProbeRequest {
    param([Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{32}$')][string]$RequestId,[string]$StateRoot='C:\ProgramData\M365-LOA-Secure-Runner')
    Assert-RunnerPathUnlinked $StateRoot
    $marker=Join-Path $StateRoot 'refresh.pending'
    Assert-RunnerPathUnlinked $marker
    if(-not(Test-Path -LiteralPath $marker) -or (Get-Content -LiteralPath $marker -Raw).Trim() -ne $RequestId){throw 'This is not the current runner verification request.'}
    $stage=Join-Path $StateRoot ('stage-'+$RequestId)
    $candidate=Join-Path $stage 'candidate.json';$result=Join-Path $stage 'result.json';$headFile=Join-Path $stage 'expected-head.txt'
    foreach($path in @($candidate,$result,$headFile)){Assert-RunnerPathUnlinked $path;if(-not(Test-Path -LiteralPath $path -PathType Leaf)){throw 'Runner request is incomplete.'}}
    $expectedHead=(Get-Content -LiteralPath $headFile -Raw).Trim()
    if($expectedHead -notmatch '^[a-f0-9]{40}$'){throw 'Invalid requested source revision.'}
    [pscustomobject]@{Candidate=$candidate;Result=$result;ExpectedHead=$expectedHead}
}
function Invoke-RunnerProbeRefresh {
    param([string[]]$AdditionalRoot)
    $identity=[Security.Principal.WindowsIdentity]::GetCurrent()
    if(-not([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'Open PowerShell 7 as Administrator to refresh runner isolation.'}
    $stateRoot=Initialize-RunnerProbeState
    $serviceSid=[Security.Principal.SecurityIdentifier]::new('S-1-5-20')
    $lockPath=Join-Path $stateRoot 'refresh.lock';Assert-RunnerPathUnlinked $lockPath
    $lock=[IO.File]::Open($lockPath,'OpenOrCreate','ReadWrite','None')
    $stage=$null;$taskName=$null
    try {
        $roots=@(Update-RunnerProtectedRoots $stateRoot $AdditionalRoot)
        # The exclusive lock excludes active refreshes. Supersede a stale request
        # while keeping ordinary jobs blocked until publication succeeds.
        $marker=Join-Path $stateRoot 'refresh.pending'
        Assert-RunnerPathUnlinked $marker
        [IO.File]::WriteAllText($marker,'administrator refresh')
        Add-RunnerPrivateRootDenial $roots
        $paths=@(Get-RunnerProbePaths -PrivateRoots $roots)
        if($paths.Count -eq 0){throw 'No sensitive paths discovered; the previous manifest is unchanged.'}
        $stage=Join-Path $stateRoot ('stage-'+[guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null
        $taskName='LOA-Isolation-'+[guid]::NewGuid().ToString('N')
        $candidate=Join-Path $stage 'candidate.json';$result=Join-Path $stage 'result.json';$verifier=Join-Path $stage 'verify.ps1'
        ConvertTo-Json -InputObject $paths | Set-Content -LiteralPath $candidate -Encoding utf8
        Set-Content -LiteralPath $result -Value '{}' -Encoding utf8
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Test-RunnerIsolation.ps1') -Destination $verifier
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'RunnerIsolation.psm1') -Destination (Join-Path $stage 'RunnerIsolation.psm1')
        $resultAcl=[IO.FileSystemAclExtensions]::GetAccessControl([IO.FileInfo]::new($result),[Security.AccessControl.AccessControlSections]::Access)
        $resultAcl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new($serviceSid,'Modify','Allow'))
        [IO.FileSystemAclExtensions]::SetAccessControl([IO.FileInfo]::new($result),$resultAcl)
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
        Set-Content -LiteralPath (Join-Path $stateRoot 'manifest-established') -Value '1' -Encoding utf8
        [IO.File]::Delete((Join-Path $stateRoot 'root-change.pending'))
        [IO.File]::Delete($marker)
        [pscustomobject]@{probeCount=$paths.Count;manifest=$destination;verified=$true}
    }finally{
        if($taskName){
            Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
            Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
        }
        if($stage -and [IO.Path]::GetFullPath($stage).StartsWith($stateRoot+'\',[StringComparison]::OrdinalIgnoreCase)){
            Remove-Item -LiteralPath $stage -Recurse -Force
        }
        $lock.Dispose()
    }
}


function Invoke-ExistingRunnerProbeRefresh {
    # Use only the existing owner-controlled repository and restricted runner.
    $repository='b5rman/M365-LOA-Secure-Build'
    $source=Split-Path -Parent $PSScriptRoot
    $branch=& git -C $source symbolic-ref --short HEAD
    if($LASTEXITCODE -ne 0 -or -not $branch){throw 'Use a named, pushed branch for runner verification.'}
    $head=& git -C $source rev-parse HEAD
    if($LASTEXITCODE -ne 0){throw 'Cannot identify source revision.'}
    $changes=& git -C $source status --porcelain --untracked-files=no
    if($LASTEXITCODE -ne 0 -or $changes){throw 'Commit and push source changes before runner verification.'}
    $remote=& gh api "repos/$repository/commits/$branch" --jq .sha
    if($LASTEXITCODE -ne 0 -or $remote -ne $head){throw 'Push this exact source revision before runner verification.'}
    $actor=& gh api user --jq .login
    if($LASTEXITCODE -ne 0 -or $actor -ne 'b5rman'){throw 'Use the repository owner GitHub CLI session.'}
    $runnerJson=& gh api "repos/$repository/actions/runners"
    if($LASTEXITCODE -ne 0){throw 'Cannot inspect the existing runner.'}
    $runner=@(($runnerJson|ConvertFrom-Json).runners|Where-Object {$_.name -eq 'DESKTOP-LOA-Secure'})
    if($runner.Count -ne 1 -or $runner[0].status -ne 'online' -or $runner[0].busy){throw 'The Secure runner must be online and idle. Retry when its current job has finished.'}
    $stateRoot=Initialize-RunnerProbeState
    $lockPath=Join-Path $stateRoot 'refresh.lock';Assert-RunnerPathUnlinked $lockPath
    $lock=[IO.File]::Open($lockPath,'OpenOrCreate','ReadWrite','None')
    $stage=$null
    try {
        $requestId=[guid]::NewGuid().ToString('N')
        $marker=Join-Path $stateRoot 'refresh.pending';Assert-RunnerPathUnlinked $marker
        Set-Content -LiteralPath $marker -Value $requestId -Encoding utf8
        $roots=@(Get-RunnerProtectedRoots $stateRoot -VerifyDirectories)
        $paths=@(Get-RunnerProbePaths -PrivateRoots $roots)
        if($paths.Count -eq 0){throw 'No sensitive files discovered; refresh remains incomplete.'}
        $stage=Join-Path $stateRoot ('stage-'+$requestId)
        New-Item -ItemType Directory -Path $stage -ErrorAction Stop|Out-Null
        $candidate=Join-Path $stage 'candidate.json';$result=Join-Path $stage 'result.json'
        ConvertTo-Json -InputObject $paths|Set-Content -LiteralPath $candidate -Encoding utf8
        Set-Content -LiteralPath $result -Value '{}' -Encoding utf8
        Set-Content -LiteralPath (Join-Path $stage 'expected-head.txt') -Value $head -Encoding utf8
        $acl=[IO.FileSystemAclExtensions]::GetAccessControl([IO.FileInfo]::new($result),[Security.AccessControl.AccessControlSections]::Access)
        $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new('S-1-5-20'),'Modify','Allow'))
        [IO.FileSystemAclExtensions]::SetAccessControl([IO.FileInfo]::new($result),$acl)
        & gh workflow run checks.yml --repo $repository --ref $branch -f "isolation_request=$requestId"
        if($LASTEXITCODE -ne 0){throw 'Cannot dispatch verification. Refresh remains incomplete.'}
        Write-Host "Existing runner verification requested for $($paths.Count) sensitive paths; no file list was sent to GitHub."
        $deadline=(Get-Date).AddMinutes(5)
        $verified=$null
        do {
            Start-Sleep -Seconds 2
            try {$verified=Get-Content -LiteralPath $result -Raw|ConvertFrom-Json} catch {$verified=$null}
        }while(($null -eq $verified -or $null -eq $verified.verified) -and (Get-Date) -lt $deadline)
        if($null -eq $verified -or $verified.verified -ne $true){throw 'Runner verification failed or timed out. The old manifest is preserved and normal checks remain blocked. Inspect the verification job, then retry the refresh.'}
        $destination=Join-Path $stateRoot 'isolation-probes.json'
        Publish-RunnerProbeManifest -Candidate $candidate -Result $result -Destination $destination
        Set-Content -LiteralPath (Join-Path $stateRoot 'manifest-established') -Value '1' -Encoding utf8
        if(Test-Path -LiteralPath (Join-Path $stateRoot 'private-roots.json')){
            [IO.File]::WriteAllText((Join-Path $stateRoot 'private-roots-established'),'1')
        }
        [IO.File]::Delete((Join-Path $stateRoot 'root-change.pending'))
        Remove-Item -LiteralPath $marker -ErrorAction Stop
        [pscustomobject]@{probeCount=$paths.Count;manifest=$destination;verified=$true;requestId=$requestId}
    }finally{
        if($stage -and [IO.Path]::GetFullPath($stage).StartsWith($stateRoot+'\',[StringComparison]::OrdinalIgnoreCase)){
            Remove-Item -LiteralPath $stage -Recurse -Force
        }
        $lock.Dispose()
    }
}
Export-ModuleMember -Function Get-RunnerDefaultRoots,Get-RunnerProtectedRoots,Add-RunnerPrivateRootDenial,Get-RunnerProbePaths,Publish-RunnerProbeManifest,Invoke-RunnerProbeRefresh,Initialize-RunnerProbeState,Assert-RunnerRefreshReady,Get-RunnerActiveManifest,Get-RunnerProbeRequest,Invoke-ExistingRunnerProbeRefresh
