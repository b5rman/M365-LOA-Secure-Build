from pathlib import Path
import subprocess, tempfile, unittest

MODULE=Path(__file__).parent/'scripts/RunnerIsolation.psm1'
class RunnerRefreshTests(unittest.TestCase):
    def test_refresh_discovery_and_publication_fail_closed(self):
        with tempfile.TemporaryDirectory(prefix='loa-refresh-test-') as scratch:
            scratch=str(Path(scratch).resolve())  # Windows services may receive 8.3 TEMP paths.
            harness=Path(scratch)/'test.ps1'
            harness.write_text(r'''param($module,$root)
$ErrorActionPreference='Stop'
Import-Module $module -Force
$workspace=Join-Path $root 'workspace';New-Item -ItemType Directory $workspace | Out-Null
$key=Join-Path $workspace 'new.key';Set-Content -LiteralPath $key -Value 'synthetic'
$plain=Join-Path $workspace 'safe.txt';Set-Content -LiteralPath $plain -Value 'ordinary'
$paths=@(Get-RunnerProbePaths -PrivateRoots @($workspace))
if($paths.Count -ne 1 -or $paths[0] -ne $key){throw ('Wrong discovery: expected '+$key+'; actual '+($paths|ConvertTo-Json -Compress))}
foreach($extension in @('.dll','.sqlite','.db')){Set-Content -LiteralPath (Join-Path $workspace ('generated'+$extension)) -Value 'synthetic'}
$expanded=@(Get-RunnerProbePaths -PrivateRoots @($workspace))
if($expanded.Count -ne 4){throw 'Generated binaries/databases omitted from probes'}
foreach($extension in @('.dll','.sqlite','.db')){Remove-Item -LiteralPath (Join-Path $workspace ('generated'+$extension))}
Remove-Item -LiteralPath $key
if(@(Get-RunnerProbePaths -PrivateRoots @($workspace)).Count -ne 0){throw 'Removed paths retained'}
Set-Content -LiteralPath $key -Value 'synthetic'
$target=Join-Path $root 'published.json';Set-Content -LiteralPath $target -Value '["previous"]'
$candidate=Join-Path $root 'candidate.json';ConvertTo-Json -InputObject @($key) | Set-Content -LiteralPath $candidate
$result=Join-Path $root 'result.json'
$hash=(Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash
foreach($bad in @(@{verified=$false;sid='S-1-5-20';probeCount=1;manifestSha256=$hash},@{verified=$true;sid='wrong';probeCount=1;manifestSha256=$hash},@{verified=$true;sid='S-1-5-20';probeCount=0;manifestSha256=$hash},@{verified=$true;sid='S-1-5-20';probeCount=1;manifestSha256='bad'})){
    $bad | ConvertTo-Json | Set-Content -LiteralPath $result
    try { Publish-RunnerProbeManifest -Candidate $candidate -Result $result -Destination $target; throw 'accepted bad result' }
    catch { if($_.Exception.Message -notlike '*verification failed*'){throw} }
    if((Get-Content -LiteralPath $target -Raw).Trim() -ne '["previous"]'){throw 'Failed refresh replaced manifest'}
}
@{verified=$true;sid='S-1-5-20';probeCount=1;manifestSha256=$hash}|ConvertTo-Json|Set-Content -LiteralPath $result
Publish-RunnerProbeManifest -Candidate $candidate -Result $result -Destination $target
if(@(Get-Content -LiteralPath $target -Raw|ConvertFrom-Json)[0] -ne $key){throw 'Publication failed'}
$inside=Join-Path $workspace 'node_modules';New-Item -ItemType Directory $inside|Out-Null
Set-Content -LiteralPath (Join-Path $inside 'inner.key') -Value 'synthetic'
$nested=Join-Path $workspace 'worktree';New-Item -ItemType Directory $nested|Out-Null
$alias=Join-Path $nested 'node_modules';New-Item -ItemType Junction -Path $alias -Target $inside|Out-Null
try {if(@(Get-RunnerProbePaths -PrivateRoots @($workspace)).Count -ne 2){throw 'Internal target should be scanned once'}}
finally {[IO.Directory]::Delete($alias)}
$sensitiveAlias=Join-Path $workspace 'output';New-Item -ItemType Junction -Path $sensitiveAlias -Target $inside|Out-Null
try {
    try {Get-RunnerProbePaths -PrivateRoots @($workspace)|Out-Null;throw 'accepted sensitive alias'}
    catch {if($_.Exception.Message -notlike '*Linked*'){throw}}
} finally {[IO.Directory]::Delete($sensitiveAlias)}
$outside=Join-Path $root 'outside';New-Item -ItemType Directory $outside|Out-Null
$link=Join-Path $workspace 'link';New-Item -ItemType Junction -Path $link -Target $outside|Out-Null
try {
    try { Get-RunnerProbePaths -PrivateRoots @($workspace)|Out-Null;throw 'accepted junction' }
    catch {if($_.Exception.Message -notlike '*Linked*'){throw}}
} finally { [IO.Directory]::Delete($link) }
''',encoding='utf-8')
            result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(MODULE),scratch],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
    def test_alternate_roots_and_idempotent_directory_denial(self):
        with tempfile.TemporaryDirectory(prefix='loa-root-policy-') as scratch:
            root=Path(scratch).resolve()
            harness=root/'test.ps1'
            harness.write_text(r"""param($module,$root)
$ErrorActionPreference='Stop'
Import-Module $module -Force
$state=New-Item -ItemType Directory (Join-Path $root 'state')
$alt=New-Item -ItemType Directory (Join-Path $root 'additional')
$file=Join-Path $alt 'fixture.key'
Set-Content -LiteralPath $file -Value 'fixture'
$list=Join-Path $state 'private-roots.json'
if(@(Get-RunnerProtectedRoots $state).Count -ne 4){throw 'Unexpected defaults'}
function ExpectFailure([scriptblock]$Action){
    try {& $Action} catch {return}
    throw 'Expected rejection'
}
Set-Content -LiteralPath $list -Value 'broken'
ExpectFailure {Get-RunnerProtectedRoots $state}
Set-Content -LiteralPath $list -Value '{}'
ExpectFailure {Get-RunnerProtectedRoots $state}
Remove-Item -LiteralPath $list
$moduleInfo=Get-Module RunnerIsolation
foreach($bad in @('relative','C:\','C:\Windows','C:\GitHub-Runners\work','C:\ProgramData','C:\Program Files\PowerShell\7',$PSHOME,'C:\Python314','\\host\share',(Join-Path $root 'missing'))){
    ExpectFailure {& $moduleInfo {param($s,$p) Update-RunnerProtectedRoots $s @($p)} $state $bad}
}
$update=Join-Path (Split-Path $module) 'Update-RunnerIsolation.ps1'
ExpectFailure {& $update -UseExistingRunner -AdditionalRoot $alt.FullName}
$established=Join-Path $state 'private-roots-established'
Set-Content -LiteralPath $established -Value '1'
ExpectFailure {Get-RunnerProtectedRoots $state}
Remove-Item -LiteralPath $established
Set-Content -LiteralPath $list -Value '["D:\\missing-synthetic-45965"]'
ExpectFailure {Get-RunnerProtectedRoots $state -VerifyDirectories}
Remove-Item -LiteralPath $list
if([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -eq 'S-1-5-20'){return}
$alias=Join-Path $root 'alias'
New-Item -ItemType Junction -Path $alias -Target $alt|Out-Null
try {ExpectFailure {& $moduleInfo {param($s,$p) Update-RunnerProtectedRoots $s @($p)} $state $alias}}
finally {[IO.Directory]::Delete($alias)}
$protected=@(& $moduleInfo {param($s,$p) Update-RunnerProtectedRoots $s @($p,$p)} $state $alt.FullName)
ExpectFailure {Assert-RunnerRefreshReady $state}
if($protected.Count -ne 5){throw 'Root persistence failed'}
Remove-Item -LiteralPath $established
& $moduleInfo {param($s) Update-RunnerProtectedRoots $s @()} $state | Out-Null
if(-not (Test-Path -LiteralPath $established)){throw 'Retry did not establish saved roots'}
$added=@(Get-RunnerProtectedRoots $state -VerifyDirectories|Where-Object {$_ -notin (Get-RunnerDefaultRoots)})
$acl=Get-Acl -LiteralPath $file
$acl.SetAccessRuleProtection($true,$true)
Set-Acl -LiteralPath $file -AclObject $acl
if(@(Get-RunnerProbePaths $added) -notcontains $file){throw 'Sensitive file with independent permissions was omitted'}
1..2|ForEach-Object {Add-RunnerPrivateRootDenial $added}
$rules=@((Get-Acl -LiteralPath $alt).GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier])|Where-Object {$_.IdentityReference.Value -eq 'S-1-5-20' -and $_.AccessControlType -eq 'Deny'})
if($rules.Count -ne 1 -or $rules[0].FileSystemRights -ne 'FullControl' -or $rules[0].InheritanceFlags -ne 'ContainerInherit,ObjectInherit'){throw 'Wrong directory deny'}
Remove-Item -LiteralPath $file
[IO.Directory]::Delete($alt.FullName)
ExpectFailure {Get-RunnerProtectedRoots $state -VerifyDirectories}
""",encoding='utf-8')
            result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(MODULE),str(root)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_existing_runner_state_and_request_guards(self):
        with tempfile.TemporaryDirectory(prefix='loa-refresh-state-') as scratch:
            root=Path(scratch).resolve();harness=root/'test.ps1'
            harness.write_text(r"""param($module,$root)
$ErrorActionPreference='Stop'
Import-Module $module -Force
$state=Join-Path $root 'state'
if([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -eq 'S-1-5-20'){
    try {Initialize-RunnerProbeState -StateRoot $state;throw 'runner prepared own state'}
    catch {if($_.Exception.Message -notlike '*maintainer account*'){throw}}
    New-Item -ItemType Directory $state|Out-Null
}else{
Initialize-RunnerProbeState -StateRoot $state | Out-Null
Initialize-RunnerProbeState -StateRoot $state | Out-Null  # Reusing existing state must also work unelevated.
$rules=(Get-Acl -LiteralPath $state).GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])
$network=@($rules|Where-Object {$_.IdentityReference.Value -eq 'S-1-5-20'})
if($network.Count -ne 1 -or ($network[0].FileSystemRights -band [Security.AccessControl.FileSystemRights]::Write)){throw 'Runner can write protected state'}
}
Assert-RunnerRefreshReady -StateRoot $state
$id=[guid]::NewGuid().ToString('N')
Set-Content -LiteralPath (Join-Path $state 'refresh.pending') -Value $id
try {Assert-RunnerRefreshReady -StateRoot $state;throw 'accepted pending refresh'}
catch {if($_.Exception.Message -notlike '*incomplete*'){throw}}
$stage=Join-Path $state ('stage-'+$id);New-Item -ItemType Directory $stage|Out-Null
Set-Content -LiteralPath (Join-Path $stage 'candidate.json') -Value '["synthetic"]'
Set-Content -LiteralPath (Join-Path $stage 'result.json') -Value '{}'
Set-Content -LiteralPath (Join-Path $stage 'expected-head.txt') -Value ('a'*40)
$request=Get-RunnerProbeRequest -StateRoot $state -RequestId $id
if($request.Candidate -ne (Join-Path $stage 'candidate.json')){throw 'Wrong candidate'}
try {Get-RunnerProbeRequest -StateRoot $state -RequestId ([guid]::NewGuid().ToString('N'));throw 'accepted stale request'}
catch {if($_.Exception.Message -notlike '*current*'){throw}}
try {Get-RunnerProbeRequest -StateRoot $state -RequestId '../outside';throw 'accepted traversal'}
catch {if($_.FullyQualifiedErrorId -ne 'ParameterArgumentValidationError,Get-RunnerProbeRequest'){throw}}
Remove-Item -LiteralPath (Join-Path $state 'refresh.pending')
$legacy=Join-Path $root 'legacy.json';Set-Content -LiteralPath $legacy -Value '["old"]'
if((Get-RunnerActiveManifest -StateRoot $state -LegacyPath $legacy) -ne $legacy){throw 'Initial migration fallback failed'}
Set-Content -LiteralPath (Join-Path $state 'manifest-established') -Value '1'
try {Get-RunnerActiveManifest -StateRoot $state -LegacyPath $legacy;throw 'accepted stale fallback'}
catch {if($_.Exception.Message -notlike '*protected manifest is missing*'){throw}}
$active=Join-Path $state 'isolation-probes.json';Set-Content -LiteralPath $active -Value '["current"]'
if((Get-RunnerActiveManifest -StateRoot $state -LegacyPath $legacy) -ne $active){throw 'Wrong active manifest'}
""",encoding='utf-8')
            result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(MODULE),str(root)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

if __name__=='__main__':unittest.main()
