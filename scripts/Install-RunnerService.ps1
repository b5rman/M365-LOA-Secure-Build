#Requires -Version 7.2
#Requires -RunAsAdministrator
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$runnerRoot='C:\GitHub-Runners\M365-LOA-Secure-Build'
$repository='b5rman/M365-LOA-Secure-Build'
$runnerName='DESKTOP-LOA-Secure'
function Wait-RunnerReady {
    param([string]$ServiceName,[string]$GhPath,[string]$Repository,[string]$RunnerName)
    # A transient Running state is not readiness. Observe a stable service first.
    Start-Sleep -Seconds 10
    for($attempt=0;$attempt -lt 30;$attempt++){
        if((Get-Service -Name $ServiceName -ErrorAction Stop).Status -ne 'Running'){
            throw 'Runner service did not stay running after start.'
        }
        try {
            $registered=& $GhPath api "repos/$Repository/actions/runners" | ConvertFrom-Json
            if($LASTEXITCODE -eq 0 -and @($registered.runners | Where-Object { $_.name -eq $RunnerName -and $_.status -eq 'online' }).Count -eq 1){return}
        } catch { # Allow transient API errors only within this bounded readiness wait.
        }
        Start-Sleep -Seconds 2
    }
    throw 'Runner did not become online within the readiness timeout.'
}
# SCM state survives a fresh source clone or loss of the local marker. Jobs cannot
# remove this administrator-managed service to trick a later elevated repair.
$existingService=@(Get-CimInstance Win32_Service -ErrorAction Stop | Where-Object { $_.PathName -like ('*'+$runnerRoot+'\bin\RunnerService.exe*') })
if($existingService.Count){throw 'Runner service already registered. Use a fresh verified installation; do not execute existing job-writable tools as Administrator.'}
$sourceRoot=Split-Path -Parent $PSScriptRoot
$provisionMarker=Join-Path $sourceRoot 'docs\runner-service-provisioned-C.json'
if(Test-Path -LiteralPath $provisionMarker){
    $state=Get-Content -LiteralPath $provisionMarker -Raw | ConvertFrom-Json
    if($state.serviceAccessGranted -ne $false){throw 'Installer already granted runner access. Never execute existing runner-writable tools as Administrator; provision a fresh verified installation.'}
}
# Always validate the runner root, including a first run or a lost marker.
$trustedSids=@([Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544')
$allowedRules=(Get-Acl -LiteralPath $runnerRoot).GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]) | Where-Object AccessControlType -eq 'Allow'
if(@($allowedRules | Where-Object { $_.IdentityReference.Value -notin $trustedSids }).Count){throw 'Runner access was broadened; pre-grant resume is unsafe.'}
Start-Transcript -LiteralPath (Join-Path $runnerRoot 'service-install.log') -Append | Out-Null
try {
    foreach($path in @('C:\GitHub-Runners',$runnerRoot)) {
        if((Get-Item -LiteralPath $path).Attributes -band [IO.FileAttributes]::ReparsePoint){throw "Runner path is a link: $path"}
    }
    $settingsPath=Join-Path $runnerRoot '.runner'
    if(Test-Path -LiteralPath $settingsPath){
        $settings=Get-Content -LiteralPath $settingsPath -Raw | ConvertFrom-Json
        if($settings.gitHubUrl.TrimEnd('/') -ne "https://github.com/$repository"){throw 'Existing runner belongs to another repository.'}
    }
    $gh=(Get-Command gh -ErrorAction Stop).Source
    $python=(Get-Command python -ErrorAction Stop).Source
    & $gh auth status
    if($LASTEXITCODE -ne 0){throw 'Authorize GitHub CLI as the repository owner first.'}
    $runners=& $gh api "repos/$repository/actions/runners" | ConvertFrom-Json
    if($LASTEXITCODE -ne 0){throw 'Cannot inspect registered runners.'}
    if(@($runners.runners | Where-Object { $_.name -eq $runnerName -and $_.busy }).Count){throw 'Wait for the active runner job to finish.'}

    # Own dependencies; never load packages from the maintainer profile.
    $venv=Join-Path $runnerRoot 'tools\python'
    if(-not(Test-Path -LiteralPath (Join-Path $venv 'Scripts\python.exe'))){
        & $python -m venv $venv
        if($LASTEXITCODE -ne 0){throw 'Cannot create runner Python environment.'}
    }
    & (Join-Path $venv 'Scripts\python.exe') -m pip install -r (Join-Path $sourceRoot 'requirements.txt')
    if($LASTEXITCODE -ne 0){throw 'Cannot install runner dependencies.'}

    # Persist this outside the job-writable installation before granting service access.
    # A future repair must never execute a job-modified interpreter/config.cmd as admin.
    if(-not(Test-Path -LiteralPath $provisionMarker)){
        $marker=[IO.File]::Open($provisionMarker,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        $marker.Dispose()
    }
    @{startedAt=(Get-Date).ToUniversalTime().ToString('o');runnerRoot=$runnerRoot;serviceAccessGranted=$false} | ConvertTo-Json | Set-Content -LiteralPath $provisionMarker -Encoding utf8
    # Restrict the service independently of editable workflow conditions.
    $serviceSid=[Security.Principal.SecurityIdentifier]::new('S-1-5-20')
    $inherit=[Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
    $probes=[Collections.Generic.List[string]]::new()
    $aclFailures=0
    foreach($privateRoot in @('D:\M365-LOA-Secure-Build','D:\M365-LOA-v2','D:\M365-LOA-Secure','D:\M365-LOA-Colleagues')){
        if(-not(Test-Path -LiteralPath $privateRoot)){continue}
        if((Get-Item -LiteralPath $privateRoot).Attributes -band [IO.FileAttributes]::ReparsePoint){throw "Private path is a link: $privateRoot"}
        Write-Output "Restricting operational workspace: $privateRoot"
        $acl=Get-Acl -LiteralPath $privateRoot
        $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new($serviceSid,'FullControl',$inherit,'None','Deny'))
        Set-Acl -LiteralPath $privateRoot -AclObject $acl
        # Protect sensitive descendants explicitly, including files with protected ACLs.
        $sensitive=Get-ChildItem -LiteralPath $privateRoot -File -Recurse -Force | Where-Object {
            $_.FullName -like '*\licence-service\private\*' -or
            $_.Extension -in @('.key','.pfx','.p12','.pem','.zip','.exe') -or
            $_.Name -in @('client-config.json','wrangler.jsonc','LOA-Connection.json','LOA-Engagement.json','BuildInfo.cs','payload.bin') -or
            $_.DirectoryName -like '*\output*'
        }
        foreach($file in $sensitive){
            if($file.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Sensitive file is a link; inspect before provisioning.'}
            $fileAcl=[IO.FileSystemAclExtensions]::GetAccessControl($file,[Security.AccessControl.AccessControlSections]::Access)
            $hasDeny=@($fileAcl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]) | Where-Object {
                $_.IdentityReference.Value -eq $serviceSid.Value -and $_.AccessControlType -eq 'Deny' -and
                ($_.FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -eq [Security.AccessControl.FileSystemRights]::FullControl
            }).Count -gt 0
            if(-not $hasDeny){
                $fileAcl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new($serviceSid,'FullControl','Deny'))
                try { [IO.FileSystemAclExtensions]::SetAccessControl($file,$fileAcl) }
                catch [System.UnauthorizedAccessException] {
                    # Some archived browser files reject ACL changes. Never bypass their
                    # protection: require actual service-account denial before registration.
                    $aclFailures++
                }
            }
            $probes.Add($file.FullName)
        }
    }
    @($probes.ToArray()) | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runnerRoot 'isolation-probes.json') -Encoding utf8
    Write-Output "Verifying $($probes.Count) sensitive paths as Network Service; $aclFailures ACL updates were refused."
    $verifier=Join-Path $runnerRoot 'tools\Test-RunnerIsolation.ps1'
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Test-RunnerIsolation.ps1') -Destination $verifier -Force
    $probeManifest=Join-Path $runnerRoot 'isolation-probes.json'
    $preflightResult=Join-Path $runnerRoot 'isolation-preflight.json'
    Set-Content -LiteralPath $preflightResult -Value '{}' -Encoding utf8
    foreach($readable in @($verifier,$probeManifest)){
        $acl=Get-Acl -LiteralPath $readable
        $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new($serviceSid,'ReadAndExecute','Allow'))
        Set-Acl -LiteralPath $readable -AclObject $acl
    }
    $acl=Get-Acl -LiteralPath $preflightResult
    $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new($serviceSid,'Modify','Allow'))
    Set-Acl -LiteralPath $preflightResult -AclObject $acl
    $taskName='LOA-Isolation-'+[guid]::NewGuid().ToString('N')
    $taskAction=New-ScheduledTaskAction -Execute 'C:\Program Files\PowerShell\7\pwsh.exe' -Argument ('-NoProfile -NonInteractive -File "'+$verifier+'" -ProbeManifest "'+$probeManifest+'" -ResultPath "'+$preflightResult+'"')
    $taskPrincipal=New-ScheduledTaskPrincipal -UserId 'S-1-5-20' -LogonType ServiceAccount
    try {
        Register-ScheduledTask -TaskName $taskName -Action $taskAction -Principal $taskPrincipal -Force | Out-Null
        Start-ScheduledTask -TaskName $taskName
        $deadline=(Get-Date).AddMinutes(3)
        do {
            Start-Sleep -Seconds 1
            $taskInfo=Get-ScheduledTaskInfo -TaskName $taskName
            $taskState=(Get-ScheduledTask -TaskName $taskName).State
        } while(($taskInfo.LastRunTime.Year -lt 2000 -or $taskState -in @('Running','Queued')) -and (Get-Date) -lt $deadline)
        if($taskState -in @('Running','Queued')){throw 'Service-account isolation verification timed out.'}
        $verified=Get-Content -LiteralPath $preflightResult -Raw | ConvertFrom-Json
        if($taskInfo.LastTaskResult -ne 0 -or $verified.verified -ne $true -or $verified.sid -ne 'S-1-5-20' -or $verified.probeCount -ne $probes.Count){
            throw "Service-account isolation verification failed. Inspect $preflightResult; no service access was granted."
        }
    } finally {
        Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    }
    Write-Output 'Service-account file access is denied. Proceeding with runner registration.'
    $runnerAcl=Get-Acl -LiteralPath $runnerRoot
    $runnerAcl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new($serviceSid,'FullControl',$inherit,'None','Allow'))
    @{startedAt=(Get-Date).ToUniversalTime().ToString('o');runnerRoot=$runnerRoot;serviceAccessGranted=$true} | ConvertTo-Json | Set-Content -LiteralPath $provisionMarker -Encoding utf8
    Set-Acl -LiteralPath $runnerRoot -AclObject $runnerAcl

    # Stop only this installation; other existing audit runners are untouched.
    $services=@(Get-CimInstance Win32_Service | Where-Object { $_.PathName -like ('*'+$runnerRoot+'\bin\RunnerService.exe*') })
    foreach($service in $services){Stop-Service -Name $service.Name -ErrorAction Stop}
    $listeners=@(Get-CimInstance Win32_Process -Filter "Name='Runner.Listener.exe'" | Where-Object { $_.ExecutablePath -eq (Join-Path $runnerRoot 'bin\Runner.Listener.exe') })
    foreach($listener in $listeners){Stop-Process -Id $listener.ProcessId -ErrorAction Stop}
    Push-Location $runnerRoot
    try {
        if(Test-Path -LiteralPath '.runner'){
            $removeToken=(& $gh api --method POST "repos/$repository/actions/runners/remove-token" | ConvertFrom-Json).token
            if($LASTEXITCODE -ne 0 -or -not $removeToken){throw 'Cannot obtain runner removal token.'}
            try { & '.\config.cmd' remove --token $removeToken; if($LASTEXITCODE -ne 0){throw 'Runner removal failed.'} }
            finally {$removeToken=$null}
        }
        $registerToken=(& $gh api --method POST "repos/$repository/actions/runners/registration-token" | ConvertFrom-Json).token
        if($LASTEXITCODE -ne 0 -or -not $registerToken){throw 'Cannot obtain registration token.'}
        try {
            & '.\config.cmd' --unattended --url "https://github.com/$repository" --token $registerToken --name $runnerName --labels 'loa-secure-build' --work '_work' --runasservice --windowslogonaccount 'NT AUTHORITY\NETWORK SERVICE'
            if($LASTEXITCODE -ne 0){throw 'Service registration failed.'}
        } finally {$registerToken=$null}
    } finally {Pop-Location}
    $servicePath=@((Join-Path $venv 'Scripts'),'C:\Python314','C:\Program Files\PowerShell\7','C:\Program Files\Git\cmd','C:\Program Files\nodejs','C:\Program Files\dotnet',"$env:SystemRoot\System32","$env:SystemRoot") -join ';'
    $envFile=Join-Path $runnerRoot '.env'
    @("PATH=$servicePath",'DOTNET_CLI_TELEMETRY_OPTOUT=1','DOTNET_NOLOGO=1') | Set-Content -LiteralPath $envFile -Encoding utf8
    $service=@(Get-CimInstance Win32_Service | Where-Object { $_.PathName -like ('*'+$runnerRoot+'\bin\RunnerService.exe*') })
    if($service.Count -ne 1){throw 'Expected one runner service.'}
    $actualSid=([Security.Principal.NTAccount]::new($service[0].StartName)).Translate([Security.Principal.SecurityIdentifier]).Value
    if($actualSid -ne 'S-1-5-20'){throw 'Runner is not configured as Network Service.'}
    Restart-Service -Name $service[0].Name -ErrorAction Stop
    Wait-RunnerReady -ServiceName $service[0].Name -GhPath $gh -Repository $repository -RunnerName $runnerName
    $shortcut=Join-Path ([Environment]::GetFolderPath('Startup')) 'LOA Secure GitHub Runner.lnk'
    if(Test-Path -LiteralPath $shortcut){
        $link=(New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
        if($link.Arguments -notlike ('*'+$runnerRoot+'\Start-Runner.ps1*')){throw 'Unexpected startup shortcut; inspect it manually.'}
        Remove-Item -LiteralPath $shortcut
    }
    @(
        '$ErrorActionPreference="Stop"',
        '$service=@(Get-Service | Where-Object Name -Like "actions.runner.b5rman-M365-LOA-Secure-Build.*")',
        'if($service.Count -ne 1){throw "Expected runner service not found."}',
        'if($service[0].Status -ne "Running"){Start-Service -Name $service[0].Name}',
        'Write-Output "The restricted runner is managed as a Windows service."'
    ) | Set-Content -LiteralPath (Join-Path $runnerRoot 'Start-Runner.ps1') -Encoding utf8
    @{completedAt=(Get-Date).ToUniversalTime().ToString('o');serviceName=$service[0].Name;account=$service[0].StartName;repository=$repository} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runnerRoot 'service-install-result.json') -Encoding utf8
    Write-Output 'Restricted service installed. Verify isolation in the next GitHub job.'
} catch {
    Write-Output ('INSTALLATION FAILED: '+$_.Exception.Message)
    throw
} finally {Stop-Transcript | Out-Null}
