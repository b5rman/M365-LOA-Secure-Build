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
