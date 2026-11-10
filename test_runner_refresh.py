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
if __name__=='__main__':unittest.main()
