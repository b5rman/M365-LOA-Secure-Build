#Requires -Version 7.2
function New-BuilderState {
    @{Busy=$false;NeedsRefresh=$false;Process=$null;ReadTask=$null;ErrorTask=$null;EndOfStream=$false;Result=$null;Invalid=$false;Action='';Started=[datetime]::UtcNow}
}
function Start-BuilderOperation($State,[hashtable]$Request,[string]$Controller) {
    if($State.Busy){throw 'An operation is already running.'}
    if($State.NeedsRefresh -and $Request.action -in @('Issue','SetExpiry','Revoke','Reactivate','Delete','package')){throw 'Refresh the key list before making another change.'}
    $info=[Diagnostics.ProcessStartInfo]::new()
    $info.FileName='python';$info.UseShellExecute=$false;$info.CreateNoWindow=$true
    $info.RedirectStandardInput=$true;$info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
    $info.StandardInputEncoding=[Text.UTF8Encoding]::new($false)
    $info.StandardOutputEncoding=[Text.UTF8Encoding]::new($false)
    $info.StandardErrorEncoding=[Text.UTF8Encoding]::new($false)
    $info.Environment['PYTHONUTF8']='1'
    $info.ArgumentList.Add('-u');$info.ArgumentList.Add($Controller)
    $process=[Diagnostics.Process]::new();$process.StartInfo=$info
    try {
        [void]$process.Start()
        $process.StandardInput.WriteLine(($Request | ConvertTo-Json -Depth 8 -Compress));$process.StandardInput.Close()
        $State.Process=$process;$State.ReadTask=$process.StandardOutput.ReadLineAsync();$State.ErrorTask=$process.StandardError.ReadToEndAsync()
        $State.EndOfStream=$false;$State.Result=$null;$State.Invalid=$false;$State.Action=$Request.action;$State.Started=[datetime]::UtcNow;$State.Busy=$true
    } catch {$process.Dispose();throw}
}
function Read-BuilderOperation($State) {
    if(-not $State.Busy){return}
    for($i=0;$i -lt 100 -and -not $State.EndOfStream -and $State.ReadTask.IsCompleted;$i++){
        try {$line=$State.ReadTask.GetAwaiter().GetResult()}catch{$line=$null;$State.Invalid=$true}
        if($null -eq $line){$State.EndOfStream=$true;break}
        try {
            if($line.Length -gt 1048576){throw 'Response too large'}
            $row=ConvertFrom-Json -InputObject $line -AsHashtable -ErrorAction Stop
            if($row.type -eq 'result'){
                if($null -ne $State.Result -or $row.ok -isnot [bool]){$State.Invalid=$true}else{$State.Result=$row}
            } elseif($row.type -eq 'progress'){Write-Output $row}else{$State.Invalid=$true}
        }catch{$State.Invalid=$true}
        $State.ReadTask=$State.Process.StandardOutput.ReadLineAsync()
    }
    if($State.EndOfStream -and $State.Process.HasExited){
        if($State.Invalid -or $null -eq $State.Result -or ($State.Process.ExitCode -ne 0 -and $State.Result.ok)){
            $State.Result=@{type='result';ok=$false;error='The operation ended without a valid completion receipt. Refresh status before retrying.'}
        }
        # Only an explicit, valid package receipt can prove failure preceded key mutations.
        $beforePackage=$State.Action -eq 'package' -and $State.Result.ContainsKey('refreshKeys') -and $State.Result.refreshKeys -is [bool] -and -not $State.Result.refreshKeys
        if(-not $State.Result.ok -and -not $beforePackage -and $State.Action -in @('Issue','SetExpiry','Revoke','Reactivate','Delete','package')){$State.NeedsRefresh=$true}
        if($State.Action -eq 'list' -and $State.Result.ok -and $State.Result.ContainsKey('keys')){$State.NeedsRefresh=$false}
        $State.Process.Dispose();$State.Process=$null;$State.Busy=$false
        Write-Output $State.Result
    }
}
function Test-BuilderVersionCompatible($Version) {
    return ($null -ne $Version -and $Version.commit -cmatch '^[0-9a-f]{40}$' -and
        $Version.compatibility.compatible -is [bool] -and $Version.compatibility.compatible -and
        $Version.compatibility.source_commit -ceq $Version.commit)
}
function Get-BuilderVersionDetail($Version) {
    if($null -eq $Version){return 'Select a Secure-compatible release to create a package.'}
    $label=if(Test-BuilderVersionCompatible $Version){'Secure compatible'}else{'Secure incompatible or unchecked'}
    $reason=if($Version.compatibility.reason){$Version.compatibility.reason}else{'Refresh versions to check compatibility.'}
    return 'Source: '+$Version.commit+[Environment]::NewLine+$Version.evidence+' | '+$label+[Environment]::NewLine+$reason
}
function Set-BuilderVersions($Combo,$Versions) {
    # Preserve the exact chosen revision, including an unavailable choice across retries.
    $previous=if($Combo.SelectedItem){$Combo.SelectedItem.commit}else{$Combo.Tag}
    $Combo.Items.Clear()
    foreach($row in $Versions){[void]$Combo.Items.Add([pscustomobject]$row)}
    $Combo.SelectedIndex=-1
    if($previous){
        $Combo.Tag=$previous
        for($i=0;$i -lt $Combo.Items.Count;$i++){
            if($Combo.Items[$i].commit -ceq $previous){$Combo.SelectedIndex=$i;return ''}
        }
        return 'The selected source revision '+$previous+' is no longer available. Select a version explicitly; no older release was substituted.'
    }
    $latest=$Combo.Items | Where-Object { (Test-BuilderVersionCompatible $_) -and $_.evidence -in @('GitHub checks passed','Source tests passed') } |
        Sort-Object -Property @{Expression={[version]$_.version};Descending=$true},@{Expression={$_.date};Descending=$true} | Select-Object -First 1
    if($null -ne $latest){$Combo.SelectedItem=$latest;$Combo.Tag=$latest.commit;return ''}
    return 'No Secure-compatible release with verified test evidence is available. Review the version list and compatibility details.'
}
function Set-BuilderPackageKeys($Combo,$Keys,[string]$Company) {
    # A single eligible key was an automatic default, not an explicit choice.
    $priorEligible=@($Combo.Items | Where-Object { -not $_.newKey }).Count
    $previous=if($priorEligible -gt 1){$Combo.SelectedItem.id}else{$null}
    $keepNew=$priorEligible -gt 0 -and $Combo.SelectedItem.newKey -and $Combo.SelectedItem.company -ieq $Company.Trim()
    $Combo.Items.Clear()
    $eligible=@($Keys | Where-Object { $_.company -ieq $Company.Trim() -and $_.status -eq 'active' -and -not $_.expired })
    foreach($key in $eligible){[void]$Combo.Items.Add([pscustomobject]@{id=$key.id;newKey=$false;display=('Reuse key '+$key.id+' | '+$key.expiry)})}
    [void]$Combo.Items.Add([pscustomobject]@{id=$null;newKey=$true;company=$Company.Trim();display='Create a new key for this company'})
    $Combo.SelectedIndex=if($keepNew){$Combo.Items.Count-1}elseif($eligible.Count -le 1){0}else{-1}
    for($i=0;$i -lt $Combo.Items.Count;$i++){if($previous -and $Combo.Items[$i].id -eq $previous){$Combo.SelectedIndex=$i;break}}
}
function Update-BuilderStartupQueue($Queue,[string]$Action,[bool]$Succeeded) {
    # Key listing is independent of source/GitHub availability. Neither action mutates data.
    if(-not $Succeeded -and $Action -ne 'versions'){$Queue.Clear()}
}
function New-BuilderWindow {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    [Windows.Forms.Application]::EnableVisualStyles()
    $view=@{}
    $form=[Windows.Forms.Form]::new();$view.Form=$form
    $form.Text='LOA Build Manager';$form.Size=[Drawing.Size]::new(1040,780);$form.MinimumSize=[Drawing.Size]::new(920,720)
    $form.StartPosition='CenterScreen';$form.Font=[Drawing.Font]::new('Segoe UI',10);$form.AutoScaleMode='Dpi'
    $form.BackColor=[Drawing.Color]::FromArgb(245,247,250)
    $layout=[Windows.Forms.TableLayoutPanel]::new();$layout.Dock='Fill';$layout.Padding=[Windows.Forms.Padding]::new(18);$layout.RowCount=4;$layout.ColumnCount=1
    [void]$layout.RowStyles.Add([Windows.Forms.RowStyle]::new('Absolute',60));[void]$layout.RowStyles.Add([Windows.Forms.RowStyle]::new('Percent',100));[void]$layout.RowStyles.Add([Windows.Forms.RowStyle]::new('Absolute',35));[void]$layout.RowStyles.Add([Windows.Forms.RowStyle]::new('Absolute',145))
    $form.Controls.Add($layout)
    $heading=[Windows.Forms.Label]::new();$heading.Text='LOA Build Manager';$heading.Font=[Drawing.Font]::new('Segoe UI',22,[Drawing.FontStyle]::Bold);$heading.ForeColor=[Drawing.Color]::FromArgb(28,53,79);$heading.Dock='Fill';$layout.Controls.Add($heading,0,0)
    $tabs=[Windows.Forms.TabControl]::new();$tabs.Dock='Fill';$view.Tabs=$tabs;$layout.Controls.Add($tabs,0,1)
    foreach($name in @('Build & Package','Company Keys','Status & Help')){$page=[Windows.Forms.TabPage]::new($name);$page.Padding=[Windows.Forms.Padding]::new(16);$page.BackColor=[Drawing.Color]::White;[void]$tabs.TabPages.Add($page)}
    function Label($text){$c=[Windows.Forms.Label]::new();$c.Text=$text;$c.AutoSize=$true;$c.Margin=[Windows.Forms.Padding]::new(0,8,0,4);return $c}
    function Button($text){$c=[Windows.Forms.Button]::new();$c.Text=$text;$c.AutoSize=$true;$c.Height=34;$c.Padding=[Windows.Forms.Padding]::new(8,3,8,3);$c.Margin=[Windows.Forms.Padding]::new(0,4,8,4);return $c}
    function Flow{$p=[Windows.Forms.FlowLayoutPanel]::new();$p.Dock='Fill';$p.AutoScroll=$true;$p.FlowDirection='TopDown';$p.WrapContents=$false;return $p}
    $build=Flow;$tabs.TabPages[0].Controls.Add($build)
    $build.Controls.Add((Label 'Select a LOA release, then choose the company and key for the ZIP.'))
    $sourceRow=[Windows.Forms.FlowLayoutPanel]::new();$sourceRow.AutoSize=$true;$sourceRow.WrapContents=$false
    $view.Source=[Windows.Forms.TextBox]::new();$view.Source.Width=560
    $view.RefreshVersions=Button 'Refresh versions';$sourceRow.Controls.Add($view.Source);$sourceRow.Controls.Add($view.RefreshVersions)
    $build.Controls.Add((Label 'LOA source repository'));$build.Controls.Add($sourceRow)
    $view.Version=[Windows.Forms.ComboBox]::new();$view.Version.Width=820;$view.Version.DropDownStyle='DropDownList';$view.Version.DisplayMember='display'
    $build.Controls.Add((Label 'LOA version / test evidence / Secure compatibility'));$build.Controls.Add($view.Version)
    $view.VersionDetail=Label 'Refresh versions to load available release points.';$view.VersionDetail.MaximumSize=[Drawing.Size]::new(830,0);$build.Controls.Add($view.VersionDetail)
    $view.Company=[Windows.Forms.TextBox]::new();$view.Company.Width=500
    $build.Controls.Add((Label 'Company'));$build.Controls.Add($view.Company)
    $view.PackageKey=[Windows.Forms.ComboBox]::new();$view.PackageKey.Width=820;$view.PackageKey.DropDownStyle='DropDownList';$view.PackageKey.DisplayMember='display'
    $build.Controls.Add((Label 'Key to include'));$build.Controls.Add($view.PackageKey)
    $view.Package=Button 'Create company ZIP';$view.Package.BackColor=[Drawing.Color]::FromArgb(35,94,145);$view.Package.ForeColor=[Drawing.Color]::White
    $buildButtons=[Windows.Forms.FlowLayoutPanel]::new();$buildButtons.AutoSize=$true;$buildButtons.Controls.Add($view.Package)
    $view.OpenOutput=Button 'Open output folder';$view.OpenOutput.Enabled=$false;$buildButtons.Controls.Add($view.OpenOutput);$build.Controls.Add($buildButtons)
    $keyLayout=[Windows.Forms.TableLayoutPanel]::new();$keyLayout.Dock='Fill';$keyLayout.RowCount=3;$keyLayout.ColumnCount=1
    [void]$keyLayout.RowStyles.Add([Windows.Forms.RowStyle]::new('Absolute',42));[void]$keyLayout.RowStyles.Add([Windows.Forms.RowStyle]::new('Percent',100));[void]$keyLayout.RowStyles.Add([Windows.Forms.RowStyle]::new('Absolute',85));$tabs.TabPages[1].Controls.Add($keyLayout)
    $keyTop=[Windows.Forms.FlowLayoutPanel]::new();$keyTop.Dock='Fill';$view.RefreshKeys=Button 'Refresh keys';$keyTop.Controls.Add($view.RefreshKeys)
    $view.History=[Windows.Forms.CheckBox]::new();$view.History.Text='Show deleted history';$view.History.AutoSize=$true;$view.History.Margin=[Windows.Forms.Padding]::new(12,12,0,0);$keyTop.Controls.Add($view.History);$keyLayout.Controls.Add($keyTop,0,0)
    $grid=[Windows.Forms.DataGridView]::new();$grid.Dock='Fill';$grid.ReadOnly=$true;$grid.AllowUserToAddRows=$false;$grid.AllowUserToDeleteRows=$false;$grid.AutoGenerateColumns=$false;$grid.MultiSelect=$false;$grid.SelectionMode='FullRowSelect';$grid.RowHeadersVisible=$false;$grid.BackgroundColor=[Drawing.Color]::White;$grid.AutoSizeColumnsMode='Fill';$view.KeysGrid=$grid
    foreach($col in @(@('company','Company',120),@('status','Status',65),@('expiry','Expiry (UTC)',110),@('expired','Expired',50),@('id','Key ID',180))){$c=[Windows.Forms.DataGridViewTextBoxColumn]::new();$c.Name=$col[0];$c.DataPropertyName=$col[0];$c.HeaderText=$col[1];$c.FillWeight=$col[2];[void]$grid.Columns.Add($c)}
    $keyLayout.Controls.Add($grid,0,1)
    $keyButtons=[Windows.Forms.FlowLayoutPanel]::new();$keyButtons.Dock='Fill'
    foreach($pair in @(@('Issue','Issue key'),@('SetExpiry','Change expiry'),@('Revoke','Revoke'),@('Reactivate','Reactivate'),@('Delete','Delete revoked key'))){$b=Button $pair[1];$view[$pair[0]]=$b;$keyButtons.Controls.Add($b)}
    $keyLayout.Controls.Add($keyButtons,0,2)
    $statusPanel=Flow;$tabs.TabPages[2].Controls.Add($statusPanel)
    $statusPanel.Controls.Add((Label 'Local build tools and connections'))
    $view.StatusText=[Windows.Forms.TextBox]::new();$view.StatusText.Multiline=$true;$view.StatusText.ReadOnly=$true;$view.StatusText.ScrollBars='Vertical';$view.StatusText.Size=[Drawing.Size]::new(820,220);$statusPanel.Controls.Add($view.StatusText)
    $statusButtons=[Windows.Forms.FlowLayoutPanel]::new();$statusButtons.AutoSize=$true
    foreach($pair in @(@('RefreshStatus','Check connections'),@('GithubLogin','Sign in to GitHub'),@('CloudflareLogin','Sign in to Cloudflare'),@('Manual','Maintainer guide'))){$b=Button $pair[1];$view[$pair[0]]=$b;$statusButtons.Controls.Add($b)}
    $statusPanel.Controls.Add($statusButtons)
    $view.Stage=Label 'Ready';$view.Stage.Dock='Fill';$layout.Controls.Add($view.Stage,0,2)
    $view.Log=[Windows.Forms.TextBox]::new();$view.Log.Multiline=$true;$view.Log.ReadOnly=$true;$view.Log.ScrollBars='Vertical';$view.Log.Dock='Fill';$view.Log.Font=[Drawing.Font]::new('Consolas',9);$layout.Controls.Add($view.Log,0,3)
    return $view
}
function Show-BuilderExpiryDialog([Windows.Forms.Form]$Owner,[string]$Title,[string]$Company,[switch]$AskCompany){
    $dialog=[Windows.Forms.Form]::new();$dialog.Text=$Title;$dialog.Size=[Drawing.Size]::new(470,280);$dialog.StartPosition='CenterParent';$dialog.FormBorderStyle='FixedDialog';$dialog.MaximizeBox=$false;$dialog.MinimizeBox=$false;$dialog.Font=$Owner.Font
    $label=[Windows.Forms.Label]::new();$label.Text='Company';$label.SetBounds(20,15,400,25);$dialog.Controls.Add($label)
    $name=[Windows.Forms.TextBox]::new();$name.Text=$Company;$name.SetBounds(20,43,410,28);$name.ReadOnly=-not $AskCompany;$dialog.Controls.Add($name)
    $none=[Windows.Forms.CheckBox]::new();$none.Text='No expiry';$none.Checked=$true;$none.SetBounds(20,82,400,28);$dialog.Controls.Add($none)
    $date=[Windows.Forms.DateTimePicker]::new();$date.Format='Custom';$date.CustomFormat="yyyy-MM-dd HH:mm:ss 'UTC'";$date.Value=[datetime]::UtcNow.AddYears(1);$date.Enabled=$false;$date.SetBounds(20,115,410,30);$dialog.Controls.Add($date)
    $none.Add_CheckedChanged({$date.Enabled=-not $none.Checked}.GetNewClosure())
    $ok=[Windows.Forms.Button]::new();$ok.Text='Confirm';$ok.SetBounds(215,165,100,35);$ok.DialogResult='OK';$dialog.Controls.Add($ok)
    $cancel=[Windows.Forms.Button]::new();$cancel.Text='Cancel';$cancel.SetBounds(330,165,100,35);$cancel.DialogResult='Cancel';$dialog.Controls.Add($cancel);$dialog.AcceptButton=$ok;$dialog.CancelButton=$cancel
    $result=$null
    if($dialog.ShowDialog($Owner) -eq 'OK'){$result=@{company=$name.Text;noExpiry=$none.Checked};if(-not $none.Checked){$result.expiry=$date.Value.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'")}}
    $dialog.Dispose();return $result
}
Export-ModuleMember -Function Test-BuilderVersionCompatible,Get-BuilderVersionDetail,Set-BuilderVersions,Update-BuilderStartupQueue,Set-BuilderPackageKeys,New-BuilderState,Start-BuilderOperation,Read-BuilderOperation,New-BuilderWindow,Show-BuilderExpiryDialog
