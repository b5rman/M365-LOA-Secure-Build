from pathlib import Path
import json, os, subprocess, sys, tempfile, unittest
from scripts.run_checks import create_snapshot, run_stage, CheckFailure
from scripts import run_checks
from scripts.check_manual import validate_manual
from unittest.mock import patch

class CheckRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.source=self.root/'source';self.source.mkdir()
        self.git('init','-q');self.git('config','core.autocrlf','false')
        (self.source/'repository-files.json').write_text(json.dumps(['repository-files.json','safe.py']))
        (self.source/'safe.py').write_text('print("original")')
        self.git('add','repository-files.json','safe.py')
    def git(self,*args):
        return subprocess.check_output(['git','-C',str(self.source),*args],stderr=subprocess.STDOUT)
    def test_snapshot_uses_working_changes_and_excludes_untracked_customer_files(self):
        (self.source/'safe.py').write_text('print("edited")')
        (self.source/'customer.key').write_text('private fixture')
        target=self.root/'snapshot';create_snapshot(self.source,target)
        self.assertEqual((target/'safe.py').read_text(),'print("edited")')
        self.assertFalse((target/'customer.key').exists())
        self.assertEqual(set(self.git('ls-files').decode().splitlines()),{'safe.py','repository-files.json'})
    def test_unstaged_secret_is_rejected_before_snapshot_copy(self):
        secret='loa_'+'a'*64;(self.source/'safe.py').write_text(secret)
        with self.assertRaises(CheckFailure) as caught:create_snapshot(self.source,self.root/'snapshot')
        self.assertNotIn(secret,str(caught.exception))
        self.assertFalse((self.root/'snapshot/safe.py').exists())
    def test_unreviewed_tracked_file_is_rejected(self):
        (self.source/'extra.py').write_text('print(1)');self.git('add','extra.py')
        with self.assertRaises(CheckFailure):create_snapshot(self.source,self.root/'snapshot')
    @unittest.skipUnless(sys.platform=='win32','Windows junction behavior')
    def test_junction_source_is_rejected(self):
        target=self.root/'external';target.mkdir();(target/'safe.py').write_text('protected')
        link=self.source/'linked'
        subprocess.run(['cmd','/c','mklink','/J',str(link),str(target)],check=True,capture_output=True)
        try:
            (self.source/'repository-files.json').write_text(json.dumps(['repository-files.json','safe.py','linked/safe.py']))
            self.git('add','repository-files.json','linked/safe.py')
            with self.assertRaises(CheckFailure):create_snapshot(self.source,self.root/'snapshot')
        finally:link.rmdir()
    def test_old_python_reports_prerequisite_before_junction_api(self):
        with patch.object(run_checks.sys,'version_info',(3,11,0)), patch.object(Path,'is_junction',side_effect=AssertionError('unavailable API used')):
            self.assertEqual(run_checks.main(),1)
    def test_manual_rejects_unresolved_placeholder_with_digits(self):
        ids=['overview','build','company','licences','test','service','troubleshooting','reference']
        document=''.join('<section id="'+value+'"></section>' for value in ids)+'<button class="copy-btn"></button>'*12
        validate_manual(document)
        with self.assertRaisesRegex(ValueError,'Unresolved'):
            validate_manual(document+'{{README_SHA256}}')
    def test_installer_refuses_existing_service_before_elevated_operations(self):
        installer=Path(__file__).parent/'scripts/Install-RunnerService.ps1'
        harness=self.root/'installer-guard.ps1'
        harness.write_text(r'''param($installer)
function Get-CimInstance { [pscustomobject]@{ PathName='"C:\GitHub-Runners\M365-LOA-Secure-Build\bin\RunnerService.exe"' } }
function Start-Transcript { throw 'Unexpected elevated operation' }
$body=(Get-Content -LiteralPath $installer -Raw).Replace('#Requires -RunAsAdministrator','').Replace('$sourceRoot=Split-Path -Parent $PSScriptRoot','$sourceRoot=$env:TEMP')
try { & ([scriptblock]::Create($body)); throw 'Installer did not refuse existing service' }
catch { if ($_.Exception.Message -notlike '*already registered*') { Write-Error $_; exit 1 } }
''',encoding='utf-8')
        result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(installer)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
    def test_installer_resumes_only_before_service_access_is_granted(self):
        installer=Path(__file__).parent/'scripts/Install-RunnerService.ps1'
        docs=self.source/'docs';docs.mkdir()
        harness=self.root/'resume-guard.ps1'
        harness.write_text(r'''param($installer,$expected)
function Get-CimInstance { }
function Get-Acl {
    $acl=[Security.AccessControl.DirectorySecurity]::new()
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.WindowsIdentity]::GetCurrent().User,'FullControl','Allow'))
    return $acl
}
function Start-Transcript { throw 'Safe pre-grant setup reached' }
$body=(Get-Content -LiteralPath $installer -Raw).Replace('#Requires -RunAsAdministrator','').Replace('$sourceRoot=Split-Path -Parent $PSScriptRoot','$sourceRoot=$env:LOA_INSTALLER_TEST_ROOT')
try { & ([scriptblock]::Create($body)); throw 'Unexpected installer completion' }
catch { if ($_.Exception.Message -notlike "*$expected*") { Write-Error $_; exit 1 } }
''',encoding='utf-8')
        for granted,expected in [(False,'Safe pre-grant setup reached'),(True,'already granted runner access')]:
            with self.subTest(granted=granted):
                (docs/'runner-service-provisioned-C.json').write_text(json.dumps({'serviceAccessGranted':granted}))
                result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(installer),expected],capture_output=True,text=True,env={**os.environ,'LOA_INSTALLER_TEST_ROOT':str(self.source)})
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
    def test_isolation_verifier_rejects_readable_files_and_unexpected_errors(self):
        verifier=Path(__file__).parent/'scripts/Test-RunnerIsolation.ps1'
        harness=self.root/'verify-isolation.ps1'
        fixture=self.root/'readable.txt';fixture.write_text('synthetic')
        harness.write_text(r'''param($verifier,$fixture)
$ErrorActionPreference='Stop'
. $verifier
try { Assert-RunnerFileIsolation -Paths @($fixture); throw 'accepted readable file' }
catch { if($_.Exception.Message -notlike '*can open*'){throw} }
try { Assert-RunnerFileIsolation -Paths @($fixture+'.missing'); throw 'accepted missing probe' }
catch { if($_.Exception.Message -notlike '*probe file is missing*'){throw} }
try { Assert-RunnerFileIsolation -Paths @('invalid'+[char]0+'path'); throw 'accepted invalid path' }
catch { if($_.Exception.Message -eq 'accepted invalid path'){throw} }
''',encoding='utf-8')
        result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(verifier),str(fixture)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
    def test_installer_checks_trust_without_marker(self):
        installer=Path(__file__).parent/'scripts/Install-RunnerService.ps1'
        harness=self.root/'missing-marker.ps1'
        harness.write_text(r'''param($installer)
function Get-CimInstance { }
function Get-Acl {
    $acl=[Security.AccessControl.DirectorySecurity]::new()
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new('S-1-5-20'),'FullControl','Allow'))
    return $acl
}
function Start-Transcript { throw 'Unsafe elevated setup reached' }
$body=(Get-Content -LiteralPath $installer -Raw).Replace('#Requires -RunAsAdministrator','').Replace('$sourceRoot=Split-Path -Parent $PSScriptRoot','$sourceRoot=$env:LOA_INSTALLER_TEST_ROOT')
try { & ([scriptblock]::Create($body)); throw 'Unsafe setup accepted' }
catch { if($_.Exception.Message -notlike '*Runner access was broadened*'){Write-Error $_;exit 1} }
''',encoding='utf-8')
        result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(installer)],capture_output=True,text=True,env={**os.environ,'LOA_INSTALLER_TEST_ROOT':str(self.source)})
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
    def test_isolation_rejects_write_only_access_without_changing_contents(self):
        verifier=Path(__file__).parent/'scripts/Test-RunnerIsolation.ps1'
        harness=self.root/'write-only.ps1';fixture=self.root/'write-only.txt';fixture.write_text('synthetic unchanged content')
        harness.write_text(r'''param($verifier,$fixture)
$ErrorActionPreference='Stop'
. $verifier
$file=Get-Item -LiteralPath $fixture
$original=[IO.FileSystemAclExtensions]::GetAccessControl($file,[Security.AccessControl.AccessControlSections]::Access)
try {
    $acl=[Security.AccessControl.FileSecurity]::new()
    $acl.SetAccessRuleProtection($true,$false)
    $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.WindowsIdentity]::GetCurrent().User,'Write','Allow'))
    [IO.FileSystemAclExtensions]::SetAccessControl($file,$acl)
    try { Assert-RunnerFileIsolation -Paths @($fixture); throw 'accepted write-only file' }
    catch { if($_.Exception.Message -notlike '*for Write*'){throw} }
} finally {
    $restore=[Security.AccessControl.FileSecurity]::new()
    $restore.SetSecurityDescriptorSddlForm($original.GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]::Access),[Security.AccessControl.AccessControlSections]::Access)
    [IO.FileSystemAclExtensions]::SetAccessControl($file,$restore)
}
''',encoding='utf-8')
        result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(verifier),str(fixture)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(fixture.read_text(),'synthetic unchanged content')
    def test_runner_readiness_requires_stable_service_and_online_registration(self):
        installer=Path(__file__).parent/'scripts/Install-RunnerService.ps1';harness=self.root/'readiness.ps1'
        harness.write_text(r'''param($installer,$mode)
$ErrorActionPreference='Stop'
$ast=[Management.Automation.Language.Parser]::ParseFile($installer,[ref]$null,[ref]$null)
$definition=$ast.Find({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Wait-RunnerReady'},$true)
if(-not $definition){throw 'Missing runner readiness check'}
Invoke-Expression $definition.Extent.Text
$script:slept=0
function Start-Sleep {param($Seconds) $script:slept+=$Seconds}
function Get-Service { if($mode -eq 'stopped'){return @{Status='Stopped'}}; return @{Status='Running'} }
function Fake-Gh {
    $global:LASTEXITCODE=0
    if($mode -eq 'api-error'){$global:LASTEXITCODE=1;return '{}'}
    $state=if($mode -eq 'online'){'online'}else{'offline'}
    return (@{runners=@(@{name='test-runner';status=$state})}|ConvertTo-Json -Depth 4)
}
try {
    Wait-RunnerReady -ServiceName 'test-service' -GhPath 'Fake-Gh' -Repository 'owner/repo' -RunnerName 'test-runner'
    if($mode -ne 'online'){throw 'accepted unhealthy runner'}
    if($script:slept -lt 10){throw 'did not wait for stable service'}
} catch {
    if($mode -eq 'online' -or $_.Exception.Message -eq 'accepted unhealthy runner'){throw}
    if($_.Exception.Message -notmatch 'did not stay running|did not become online'){throw}
}
''',encoding='utf-8')
        for mode in ['stopped','offline','api-error','online']:
            with self.subTest(mode=mode):
                result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(installer),mode],capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
    def test_failed_stage_is_recorded_and_fails(self):
        log=self.root/'logs';log.mkdir();results=[]
        with self.assertRaises(CheckFailure):run_stage('intentional failure',[sys.executable,'-c','print("failure evidence");raise SystemExit(7)'],self.source,log,results)
        self.assertEqual(results[0]['exit_code'],7)
        self.assertEqual(results[0]['status'],'failed')
        self.assertIn('failure evidence',(log/results[0]['log']).read_text())

if __name__=='__main__':unittest.main()
