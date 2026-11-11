#Requires -Version 7.2
param([string]$Workspace=(Split-Path $PSScriptRoot -Parent),[string]$SourceRepo='D:\M365-LOA-v2',[switch]$NoAutoRefresh)
$ErrorActionPreference='Stop'
Import-Module (Join-Path $PSScriptRoot 'Ui.psm1') -Force
$script:view=New-BuilderWindow
$script:state=New-BuilderState
$script:state.NeedsRefresh=$true
$script:keys=@();$script:zip=$null;$script:startup=[Collections.Generic.Queue[string]]::new()
$view.Source.Text=$SourceRepo
$controller=Join-Path $PSScriptRoot 'cli.py'
function Notice([string]$Text){[void][Windows.Forms.MessageBox]::Show($view.Form,$Text,'LOA Build Manager','OK','Information')}
function Log([string]$Text){$view.Log.AppendText($Text+[Environment]::NewLine);if($view.Log.TextLength -gt 40000){$view.Log.Text=$view.Log.Text.Substring($view.Log.TextLength-30000)};$view.Log.SelectionStart=$view.Log.TextLength;$view.Log.ScrollToCaret()}
function Sync-Controls {
    foreach($name in @('Source','RefreshVersions','Version','Company','PackageKey','RefreshKeys','History','Issue','SetExpiry','Revoke','Reactivate','Delete','RefreshStatus','GithubLogin','CloudflareLogin')){$view[$name].Enabled=-not $state.Busy}
    foreach($name in @('Issue','SetExpiry','Revoke','Reactivate','Delete')){if($state.NeedsRefresh){$view[$name].Enabled=$false}}
    $view.Package.Enabled=(-not $state.Busy -and -not $state.NeedsRefresh -and $null -ne $view.Version.SelectedItem -and $null -ne $view.PackageKey.SelectedItem -and -not [string]::IsNullOrWhiteSpace($view.Company.Text))
    $view.OpenOutput.Enabled=(-not $state.Busy -and $null -ne $script:zip)
}
function Start-Action([hashtable]$Request){
    try {
        $Request.workspace=$Workspace;$Request.source=$view.Source.Text
        Start-BuilderOperation $state $Request $controller
        $view.Stage.Text='Running: '+$Request.action;Log ('Started '+$Request.action);Sync-Controls
    }catch{Notice $_.Exception.Message}
}
function Refresh-PackageKeys {
    $previous=$view.PackageKey.SelectedItem.id
    $view.PackageKey.Items.Clear()
    foreach($key in $script:keys){
        if($key.company -ieq $view.Company.Text.Trim() -and $key.status -eq 'active' -and -not $key.expired){[void]$view.PackageKey.Items.Add([pscustomobject]@{id=$key.id;newKey=$false;display=('Reuse key '+$key.id+' | '+$key.expiry)})}
    }
    [void]$view.PackageKey.Items.Add([pscustomobject]@{id=$null;newKey=$true;display='Create a new key for this company'})
    $view.PackageKey.SelectedIndex=0
    for($i=0;$i -lt $view.PackageKey.Items.Count;$i++){if($previous -and $view.PackageKey.Items[$i].id -eq $previous){$view.PackageKey.SelectedIndex=$i;break}}
    Sync-Controls
}
function Render-Keys {
    $view.KeysGrid.Rows.Clear()
    foreach($key in $script:keys){
        if($key.status -eq 'deleted' -and -not $view.History.Checked){continue}
        $index=$view.KeysGrid.Rows.Add($key.company,$key.status,$key.expiry,$key.expired,$key.id)
        $view.KeysGrid.Rows[$index].Tag=$key
    }
    if([string]::IsNullOrWhiteSpace($view.Company.Text)){
        $first=$script:keys | Where-Object { $_.status -eq 'active' -and -not $_.expired } | Select-Object -First 1
        if($first){$view.Company.Text=$first.company}
    }
    Refresh-PackageKeys
}
function Selected-Key {
    if($view.KeysGrid.SelectedRows.Count -ne 1){Notice 'Select a key first.';return $null}
    $key=$view.KeysGrid.SelectedRows[0].Tag
    if($key.status -eq 'deleted'){Notice 'Deleted history is read-only.';return $null}
    return $key
}
function Open-Local([string]$Path){
    if(-not (Test-Path -LiteralPath $Path)){Notice 'The file or folder is not available yet.';return}
    $info=[Diagnostics.ProcessStartInfo]::new();$info.FileName=$Path;$info.UseShellExecute=$true;[void][Diagnostics.Process]::Start($info)
}
$view.RefreshVersions.Add_Click({Start-Action @{action='versions';refresh=$true}})
$view.RefreshKeys.Add_Click({Start-Action @{action='list';includeDeleted=$true}})
$view.History.Add_CheckedChanged({Render-Keys})
$view.Company.Add_TextChanged({Refresh-PackageKeys})
$view.PackageKey.Add_SelectedIndexChanged({Sync-Controls})
$view.Version.Add_SelectedIndexChanged({
    if($view.Version.SelectedItem){$v=$view.Version.SelectedItem;$view.VersionDetail.Text='Source: '+$v.commit+[Environment]::NewLine+'The release command runs its checks before publishing a package.'}
    Sync-Controls
})
$view.Package.Add_Click({
    $version=$view.Version.SelectedItem;$key=$view.PackageKey.SelectedItem
    if(-not $version -or -not $key){return}
    $request=@{action='package';company=$view.Company.Text;version=$version.version;commit=$version.commit;newKey=$key.newKey}
    if($key.newKey){
        $choice=Show-BuilderExpiryDialog $view.Form 'Create a new company key and ZIP' $view.Company.Text
        if($null -eq $choice){return};if($choice.expiry){$request.expiry=$choice.expiry}
    }else{$request.id=$key.id}
    $script:zip=$null;Start-Action $request
})
$view.OpenOutput.Add_Click({if($script:zip){Open-Local (Split-Path $script:zip -Parent)}})
$view.Issue.Add_Click({
    $choice=Show-BuilderExpiryDialog $view.Form 'Issue a company key' $view.Company.Text -AskCompany
    if($null -ne $choice){$choice.action='Issue';Start-Action $choice}
})
$view.SetExpiry.Add_Click({
    $key=Selected-Key;if($null -eq $key){return}
    $choice=Show-BuilderExpiryDialog $view.Form 'Change expiry of the existing key' $key.company
    if($null -ne $choice){$choice.action='SetExpiry';$choice.id=$key.id;Start-Action $choice}
})
$view.Revoke.Add_Click({
    $key=Selected-Key;if($null -eq $key){return}
    if([Windows.Forms.MessageBox]::Show($view.Form,('Revoke the key for '+$key.company+'?'+[Environment]::NewLine+$key.id),'Confirm revocation','YesNo','Warning') -eq 'Yes'){Start-Action @{action='Revoke';id=$key.id}}
})
$view.Reactivate.Add_Click({$key=Selected-Key;if($null -ne $key){Start-Action @{action='Reactivate';id=$key.id}}})
$view.Delete.Add_Click({
    $key=Selected-Key;if($null -eq $key){return}
    if($key.status -ne 'revoked'){Notice 'Revoke the key before deleting it.';return}
    if([Windows.Forms.MessageBox]::Show($view.Form,('Permanently delete the revoked key for '+$key.company+'?'+[Environment]::NewLine+$key.id+[Environment]::NewLine+'Private history is retained. This key cannot be restored.'),'Confirm deletion','YesNo','Warning') -eq 'Yes'){Start-Action @{action='Delete';id=$key.id}}
})
$view.RefreshStatus.Add_Click({Start-Action @{action='status'}})
$view.GithubLogin.Add_Click({Start-Action @{action='github-login'}})
$view.CloudflareLogin.Add_Click({Start-Action @{action='cloudflare-login'}})
$view.Manual.Add_Click({Open-Local (Join-Path $Workspace 'MAINTAINER-GUIDE.html')})
$timer=[Windows.Forms.Timer]::new();$timer.Interval=150
$timer.Add_Tick({
    try {
        if($state.Busy){
            foreach($event in @(Read-BuilderOperation $state)){
                if($event.type -eq 'progress'){Log $event.message}
                elseif($event.type -eq 'result'){
                    if($event.ok){
                        if($event.ContainsKey('versions')){
                            $view.Version.Items.Clear();foreach($row in $event.versions){[void]$view.Version.Items.Add([pscustomobject]$row)}
                            if($view.Version.Items.Count){$view.Version.SelectedIndex=0;for($i=0;$i -lt $view.Version.Items.Count;$i++){if($view.Version.Items[$i].evidence -in @('GitHub checks passed','Source tests passed')){$view.Version.SelectedIndex=$i;break}}}
                            if($event.warning){Log $event.warning};Log ('Version evidence checked at '+$event.checkedAt)
                        }
                        if($event.ContainsKey('keys')){$script:keys=@($event.keys);Render-Keys}
                        if($event.ContainsKey('status')){$view.StatusText.Text=($event.status | ForEach-Object { $_.item+': '+$_.status }) -join [Environment]::NewLine}
                        if($event.zip){$script:zip=$event.zip;Log ('Ready to send: '+$script:zip);$script:startup.Enqueue('list')}
                        if($event.message){Log $event.message}
                        $view.Stage.Text='Completed: '+$state.Action
                    }else{
                        Log ('FAILED: '+$event.error);$view.Stage.Text='Failed: '+$state.Action
                        if($state.NeedsRefresh){Log 'Refresh keys before retrying. The remote operation may already have applied.'}
                        $script:startup.Clear()
                    }
                    if($event.log){Log ('Log: '+$event.log)}
                    Sync-Controls
                }
            }
            if($state.Busy){$view.Stage.Text='Running: '+$state.Action+' | '+([datetime]::UtcNow-$state.Started).ToString('hh\:mm\:ss')}
        } elseif($script:startup.Count){$next=$script:startup.Dequeue();Start-Action @{action=$next;includeDeleted=$true}}
    }catch{Log ('UI error: '+$_.Exception.Message);$script:startup.Clear()}
})
$view.Form.Add_FormClosing({param($sender,$eventArgs)if($state.Busy){$eventArgs.Cancel=$true;Notice 'An operation is still running. Let it finish before closing the manager.'}})
$view.Form.Add_Shown({
    if(-not $NoAutoRefresh){$script:startup.Enqueue('versions');$script:startup.Enqueue('list')}
    Sync-Controls;$timer.Start()
})
try{[void]$view.Form.ShowDialog()}finally{$timer.Stop();$timer.Dispose();$view.Form.Dispose()}
