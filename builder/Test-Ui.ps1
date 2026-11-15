#Requires -Version 7.2
$ErrorActionPreference='Stop'
$module=Join-Path $PSScriptRoot 'Ui.psm1'
if(-not (Test-Path -LiteralPath $module)){throw 'UI operation controller is not implemented'}
Import-Module $module -Force
function Assert($condition,$message){if(-not $condition){throw $message}}
$folder=Join-Path ([IO.Path]::GetTempPath()) ('loa-ui-test-'+[guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($folder) | Out-Null
try {
    $fake=Join-Path $folder 'fake controller.py'
    @('import json, sys, time','request=json.loads(sys.stdin.readline())','print(json.dumps({"type":"progress","message":request.get("company","progress")}),flush=True)','time.sleep(.15)','if request["action"]=="Revoke":','    print(json.dumps({"type":"result","ok":False,"refreshKeys":True,"error":"uncertain"}),flush=True)','    sys.exit(1)','print(json.dumps({"type":"result","ok":True,"keys":[]}),flush=True)') | Set-Content -LiteralPath $fake -Encoding utf8
    $queue=[Collections.Generic.Queue[string]]::new();$queue.Enqueue('list')
    Update-BuilderStartupQueue $queue 'versions' $false
    Assert ($queue.Count -eq 1 -and $queue.Peek() -eq 'list') 'Failed version lookup discarded independent key refresh'
    Update-BuilderStartupQueue $queue 'list' $false
    Assert ($queue.Count -eq 0) 'Unexpected startup queue after failed key refresh'
    $state=New-BuilderState
    Start-BuilderOperation $state @{action='Revoke';company='A & B $(whoami)'} $fake
    $blocked=$false
    try {Start-BuilderOperation $state @{action='Issue'} $fake}catch{$blocked=$true}
    Assert $blocked 'A duplicate operation started while busy'
    $messages=@()
    while($state.Busy){$messages+=@(Read-BuilderOperation $state);Start-Sleep -Milliseconds 30}
    Assert $state.NeedsRefresh 'Uncertain mutation did not require refresh'
    Assert (-not $state.Result.ok) 'Failed mutation was displayed as success'
    Assert ($messages.message -contains 'A & B $(whoami)') 'Request text was not passed as literal data'
    $blocked=$false
    try {Start-BuilderOperation $state @{action='Issue'} $fake}catch{$blocked=$true}
    Assert $blocked 'Mutation allowed before refresh'
    Start-BuilderOperation $state @{action='list'} $fake
    while($state.Busy){Read-BuilderOperation $state | Out-Null;Start-Sleep -Milliseconds 30}
    Assert (-not $state.NeedsRefresh) 'Successful refresh did not clear uncertainty'
    "print('broken json')" | Set-Content -LiteralPath $fake -Encoding utf8
    Start-BuilderOperation $state @{action='versions'} $fake
    while($state.Busy){Read-BuilderOperation $state | Out-Null;Start-Sleep -Milliseconds 30}
    Assert (-not $state.Result.ok) 'Malformed output was accepted as success'
    @('import json, sys','request=json.loads(sys.stdin.readline())','row={"type":"result","ok":False,"error":"build failed"}','mode=request.get("company")','if mode=="before-package": row["refreshKeys"]=False','elif mode=="invalid-flag": row["refreshKeys"]="false"','elif mode=="invalid-protocol":','    row["refreshKeys"]=False','    print("broken json")','print(json.dumps(row))','sys.exit(1)') | Set-Content -LiteralPath $fake -Encoding utf8
    foreach($mode in @('before-package','unknown','invalid-flag','invalid-protocol')){
        $packageState=New-BuilderState
        Start-BuilderOperation $packageState @{action='package';company=$mode} $fake
        while($packageState.Busy){Read-BuilderOperation $packageState | Out-Null;Start-Sleep -Milliseconds 30}
        Assert (-not $packageState.Result.ok) 'Failed package displayed as success'
        if($mode -eq 'before-package'){
            Assert (-not $packageState.NeedsRefresh) 'Known build-only failure incorrectly requires key refresh'
        }else{
            Assert $packageState.NeedsRefresh ('Uncertain package failure must require refresh: '+$mode)
        }
    }
    $view=New-BuilderWindow
    Assert ($view.Tabs.TabPages.Count -eq 3) 'Expected three working areas'
    Assert ($view.Version.DropDownStyle -eq 'DropDownList') 'Version field accepts arbitrary source text'
    Assert ($view.KeysGrid.ReadOnly) 'Key grid should be read-only'
    $shaA='a'*40;$shaB='b'*40;$shaC='c'*40
    $versions=@(
        @{version='0.9.236';commit=$shaC;date='2026-11-16';evidence='GitHub checks passed';display='v236';compatibility=@{compatible=$false;source_commit=$shaC;reason='Runtime contract unsupported'}},
        @{version='0.9.234';commit=$shaA;date='2026-11-14';evidence='Source tests passed';display='v234';compatibility=@{compatible=$true;source_commit=$shaA;reason='Reviewed contract'}},
        @{version='0.9.235';commit=$shaB;date='2026-11-15';evidence='GitHub checks passed';display='v235';compatibility=@{compatible=$true;source_commit=$shaB;reason='Reviewed contract'}}
    )
    Set-BuilderVersions $view.Version $versions | Out-Null
    Assert ($view.Version.SelectedItem.commit -eq $shaB) 'Initial default was not the latest compatible tested release'
    $view.Version.SelectedIndex=0
    Set-BuilderVersions $view.Version $versions | Out-Null
    Assert ($view.Version.SelectedItem.commit -eq $shaC) 'Explicit incompatible revision was silently replaced'
    Assert (-not (Test-BuilderVersionCompatible $view.Version.SelectedItem)) 'Incompatible version can be packaged'
    Assert ((Get-BuilderVersionDetail $view.Version.SelectedItem) -like '*Runtime contract unsupported*') 'Compatibility reason is not displayed'
    $message=Set-BuilderVersions $view.Version @($versions[1],$versions[2])
    Assert ($view.Version.SelectedIndex -eq -1) 'Disappearing selected revision silently fell back'
    Assert ($message -like '*no longer available*') 'Missing selected revision was not explained'
    Set-BuilderVersions $view.Version @($versions[1],$versions[2]) | Out-Null
    Assert ($view.Version.SelectedIndex -eq -1) 'Repeated refresh silently replaced missing selection'
    $view.Version.SelectedIndex=1
    Set-BuilderVersions $view.Version @($versions[2],$versions[1]) | Out-Null
    Assert ($view.Version.SelectedItem.commit -eq $shaB) 'Selected SHA was lost when refresh reordered releases'
    Assert (Test-BuilderVersionCompatible $view.Version.SelectedItem) 'Compatible revision blocked'
    Assert (-not (Test-BuilderVersionCompatible ([pscustomobject]@{commit=$shaA}))) 'Unchecked revision can be packaged'
    Assert (-not (Test-BuilderVersionCompatible ([pscustomobject]@{commit=$shaA;compatibility=@{compatible='true';source_commit=$shaA}}))) 'String compatibility flag accepted'
    Assert (-not (Test-BuilderVersionCompatible ([pscustomobject]@{commit=$shaA;compatibility=@{compatible=$true;source_commit=$shaB}}))) 'Compatibility from another revision accepted'
    $view.Version.Items.Clear();$view.Version.Tag=$null
    $unchecked=@{version='0.9.235';commit=$shaB;date='2026-11-15';evidence='Checks passed; test execution unverified';display='unverified';compatibility=@{compatible=$true;source_commit=$shaB;reason='Reviewed contract'}}
    Set-BuilderVersions $view.Version @($versions[0],$unchecked) | Out-Null
    Assert ($view.Version.SelectedIndex -eq -1) 'Untested or incompatible release became an automatic default'


    $keys=@(@{id='1';company='Example';status='active';expired=$false;expiry='No expiry'},@{id='2';company='Example';status='active';expired=$false;expiry='No expiry'})
    Set-BuilderPackageKeys $view.PackageKey $keys 'Example'
    Assert ($view.PackageKey.SelectedIndex -eq -1) 'Multiple active keys silently chose one'
    Set-BuilderPackageKeys $view.PackageKey @($keys[0]) 'Example'
    Set-BuilderPackageKeys $view.PackageKey $keys 'Example'
    Assert ($view.PackageKey.SelectedIndex -eq -1) 'An automatic single-key default survived a newly ambiguous list'
    $view.PackageKey.SelectedIndex=1
    Set-BuilderPackageKeys $view.PackageKey $keys 'Example'
    Assert ($view.PackageKey.SelectedItem.id -eq '2') 'Explicit key selection was lost on refresh'
    Set-BuilderPackageKeys $view.PackageKey @($keys[0]) 'Example'
    $view.PackageKey.SelectedIndex=1
    Set-BuilderPackageKeys $view.PackageKey @($keys[0]) 'Example'
    Assert $view.PackageKey.SelectedItem.newKey 'Refresh replaced a deliberate new-key choice with an existing key'
    $other=@{id='3';company='Other';status='active';expired=$false;expiry='No expiry'}
    Set-BuilderPackageKeys $view.PackageKey @($other) 'Other'
    Assert ($view.PackageKey.SelectedItem.id -eq '3') 'New-key choice leaked to a different company'
    $view.Form.Dispose()
    Write-Output 'Build Manager UI tests passed: busy gate, safe arguments, uncertainty, refresh, malformed output and window construction.'
} finally {
    if(Test-Path -LiteralPath $fake){Remove-Item -LiteralPath $fake -Force}
    [IO.Directory]::Delete($folder)
}
