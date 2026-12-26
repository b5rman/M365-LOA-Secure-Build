from pathlib import Path
import io, struct, zipfile
import concurrent.futures, json, os, re, shutil, subprocess, sys, tempfile, time, unittest

BUILD = Path(__file__).resolve().parent
EXE = BUILD/'fixture-publish/M365-LOA.exe'

def controlled_launcher(project):
    """Compile only in a disposable copy. The signed response replaces HTTP transport, never the gate."""
    project=Path(project)
    program=project/'Program.cs'
    source=program.read_text(encoding='utf-8-sig')
    transport='new System.Net.Http.HttpClientHandler { AllowAutoRedirect = false }'
    public='LicenceSettings.Endpoint, LicenceSettings.PublicKey'
    if source.count(transport)!=1 or source.count(public)!=1:
        raise ValueError('Offline launcher test requires the production licence adapter')
    source=source.replace(transport,'new OfflineTransport()').replace(public,
        '"https://example.invalid/v1/validate", OfflineTransport.PublicKey')
    program.write_text(source,encoding='utf-8')
    (project/'OfflineTransport.cs').write_text("""
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

internal sealed class OfflineTransport : HttpMessageHandler
{
    static readonly ECDsa Signer = ECDsa.Create(ECCurve.NamedCurves.nistP256);
    public static string PublicKey => Convert.ToBase64String(Signer.ExportSubjectPublicKeyInfo());
    static string B64(byte[] value) => Convert.ToBase64String(value).TrimEnd('=').Replace('+','-').Replace('/','_');
    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
    {
        using var body = JsonDocument.Parse(await request.Content!.ReadAsStringAsync(token));
        var root = body.RootElement;
        if (root.EnumerateObject().Count() != 2 || request.RequestUri!.AbsoluteUri != "https://example.invalid/v1/validate")
            return new(HttpStatusCode.BadRequest);
        string key = root.GetProperty("key").GetString()!;
        if (key == "loa_" + new string('c',64)) throw new HttpRequestException("offline");
        string status = key == "loa_" + new string('a',64) ? "active" : "revoked";
        long now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        byte[] payload = JsonSerializer.SerializeToUtf8Bytes(new {
            version=1, nonce=root.GetProperty("nonce").GetString(), status, issuedAt=now, expiresAt=now+60,
            keyHash=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(key))).ToLowerInvariant()
        });
        var signature = Signer.SignData(payload, HashAlgorithmName.SHA256, DSASignatureFormat.IeeeP1363FixedFieldConcatenation);
        return new(HttpStatusCode.OK) { Content = new StringContent(JsonSerializer.Serialize(new {payload=B64(payload), signature=B64(signature)})) };
    }
}
""",encoding='utf-8')
    output=project/'publish'
    result=subprocess.run(['dotnet','publish',project/'Launcher.csproj','-c','Release',
                           '-p:PublishAot=false','-p:SelfContained=false','-p:PublishSingleFile=true',
                           '-p:NuGetAudit=false','--source','https://api.nuget.org/v3/index.json','--output',output],cwd=project,capture_output=True,text=True,timeout=180)
    if result.returncode:
        raise RuntimeError(result.stdout+result.stderr)
    return output/'M365-LOA.exe'


class ReviewBootstrapTests(unittest.TestCase):
    def synthetic_payload(self):
        files = io.BytesIO()
        with zipfile.ZipFile(files, 'w') as archive:
            archive.write(BUILD/'memory-loader.ps1', 'memory-loader.ps1')
            archive.writestr('Invoke-M365LOA.ps1', "param($ConsultantReviewRoot,$OutputProfile) throw 'Unexpected audit'")
            for module in ('Helpers','TagDisplay','AssessmentText','RemediationText','RemediationEngine',
                           'ExcelWriter','ReportSnapshot','SecureReports','ReportReproduce','ConsultantReviewWorkbook'):
                archive.writestr(f'modules/{module}.psm1', 'Export-ModuleMember -Function @()')
            archive.writestr('modules/ConsultantReview.psm1', """
function Invoke-LoaConsultantReview {
    param($Operation,$ConsultantReviewFolder,$Destination,$SupersedeRevision,$CorrectionReason)
    if (Test-Path -LiteralPath (Join-Path $global:LoaMemoryRoot 'LOA-Connection.json')) { throw 'Read tenant config' }
    if ($Operation -eq 'Validate' -and $ConsultantReviewFolder -eq 'unexpected') {
        return [pscustomobject]@{ExitCode=0; Outcome='Restricted'; Conflicts=1}
    }
    if ($Operation -eq 'Validate' -and $ConsultantReviewFolder -eq 'quoted folder') {
        return [pscustomobject]@{ExitCode=0; Outcome='Validated'}
    }
    if ($Operation -ne 'Apply' -or $ConsultantReviewFolder -ne 'quoted folder' -or $Destination -ne 'new reports' -or
        $SupersedeRevision -ne 2 -or $CorrectionReason -ne 'correct answer') {throw 'Wrong arguments'}
    if ((Get-LoaMemoryInventory)['modules/Helpers.psm1'] -cnotmatch '^[A-F0-9]{64}$') {throw 'Missing inventory'}
    [pscustomobject]@{ExitCode=2; Outcome='Blocked'}
}
Export-ModuleMember -Function Invoke-LoaConsultantReview
""")
        return files.getvalue(),len(archive.namelist())

    def test_bootstrap_rejects_abbreviated_profile_conflict(self):
        payload,_=self.synthetic_payload()
        header=dict(RuntimeRoot=str(BUILD),Entry='Invoke-M365LOA.ps1',ReviewVersion=1,
                    Arguments=['-ConsultantReviewR','quoted folder','-OutputP','Standard'])
        data=b''.join(struct.pack('<i',len(part))+part for part in (json.dumps(header).encode(),payload))
        result=subprocess.run([os.environ.get('LOA_BUILD_PWSH','pwsh'),'-NoProfile','-File',BUILD/'bootstrap.ps1'],
                              input=data,capture_output=True,timeout=40)
        self.assertEqual(result.returncode,1)
        self.assertIn(b'requires the Secure output profile',result.stderr)

    def test_inventory_detects_reference_data_drift(self):
        with tempfile.TemporaryDirectory(dir=BUILD) as folder:
            root=Path(folder)
            (root/'data').mkdir()
            (root/'data/M365SkuPricing.csv').write_bytes(b'original')
            shutil.copyfile(BUILD/'memory-loader.ps1',root/'memory-loader.ps1')
            script="""
$ErrorActionPreference='Stop'
$key='data/M365SkuPricing.csv'
$files=@{$key=[Text.Encoding]::UTF8.GetBytes('embedded')}
. ./memory-loader.ps1 -Files $files -RuntimeRoot $PWD -ReviewVersion 1
if((Get-LoaMemoryInventory)[$key] -cne (Get-FileHash $key).Hash){exit 2}
Set-Content -LiteralPath $key -Value 'changed'
try {$null=Get-LoaMemoryInventory} catch {if($_.Exception.Message -eq 'Review reference data changed.'){exit 0}}
exit 1
"""
            result=subprocess.run([os.environ.get('LOA_BUILD_PWSH','pwsh'),'-NoProfile','-Command',script],
                                  cwd=root,capture_output=True,timeout=40)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_unexpected_validation_cannot_authorize_publication(self):
        payload,_=self.synthetic_payload()
        header=dict(RuntimeRoot=str(BUILD),Entry='Review',ReviewVersion=1,
                    Review=dict(Operation='Validate',ConsultantReviewFolder='unexpected'))
        data=b''.join(struct.pack('<i',len(part))+part for part in (json.dumps(header).encode(),payload))
        result=subprocess.run([os.environ.get('LOA_BUILD_PWSH','pwsh'),'-NoProfile','-File',BUILD/'bootstrap.ps1'],
                              input=data,capture_output=True,timeout=40)
        self.assertEqual(result.returncode,1)
        self.assertIn(b'Review could not be completed',result.stderr)

    def test_typed_review_dispatch(self):
        payload,_=self.synthetic_payload()
        header = dict(RuntimeRoot=str(BUILD), Entry='Review', ReviewVersion=1,
                      Review=dict(Operation='Apply', ConsultantReviewFolder='quoted folder', Destination='new reports',
                                  SupersedeRevision=2, CorrectionReason='correct answer'))
        for version, expected in [(1,2),(0,1)]:
            header['ReviewVersion']=version
            data=b''.join(struct.pack('<i',len(part))+part for part in (json.dumps(header).encode(),payload))
            result=subprocess.run([os.environ.get('LOA_BUILD_PWSH','pwsh'),'-NoProfile','-File',BUILD/'bootstrap.ps1'],
                                  input=data,capture_output=True,timeout=40)
            self.assertEqual(result.returncode,expected,result.stderr)


    def test_offline_gate_and_routing(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        with tempfile.TemporaryDirectory(dir=BUILD) as folder:
            root=Path(folder)
            if 'class LicenceClient' in (BUILD/'launcher/Program.cs').read_text(encoding='utf-8-sig'):
                project=root/'launcher'
                project.mkdir()
                shutil.copyfile(BUILD/'launcher/Program.cs',project/'Program.cs')
            else:
                from test_release_licence import guide_fixture, apply_licence_contract, CAPABILITY
                tool,build=guide_fixture(root)
                apply_licence_contract(tool,build,CAPABILITY)
                project=build/'launcher'
            shutil.copyfile(BUILD/'launcher/Launcher.csproj',project/'Launcher.csproj')
            shutil.copyfile(BUILD/'bootstrap.ps1',project/'bootstrap.ps1')
            payload,count=self.synthetic_payload()
            key=AESGCM.generate_key(256)
            nonce=os.urandom(12)
            cipher=AESGCM(key).encrypt(nonce,payload,b'M365-LOA-Package-v1')
            (project/'payload.bin').write_bytes(b'LOA1'+nonce+cipher[-16:]+cipher[:-16])
            (project/'BuildInfo.cs').write_text('internal static class BuildInfo { internal static readonly byte[] Key = new byte[] {'+
                ','.join(map(str,key))+'}; internal const int FileCount = '+str(count)+'; }' +
                'internal static partial class Program { static partial void EnableReview(ref bool enabled) => enabled=true; }')
            exe=controlled_launcher(project)
            (exe.parent/'LOA-Connection.json').write_text('private-connection-canary')
            def launch(*args):
                run=subprocess.run([exe,*args],cwd=root,text=True,capture_output=True,timeout=60)
                self.assertNotIn('private-connection-canary',run.stderr+run.stdout)
                self.assertFalse((root/'new reports').exists())
                return run
            for switch in ('--validate-review','--apply-review','-ConsultantReviewRoot'):
                self.assertIn(switch,launch('--help').stdout)
            for profile in ('Standard','invalid'):
                result=launch('-OutputProfile',profile,'-ConsultantReviewRoot','quoted folder')
                self.assertEqual(result.returncode,1)
                self.assertIn('requires the Secure output profile',result.stderr)
            validate=['--validate-review','-ConsultantReviewFolder','quoted folder']
            apply=['--apply-review',*validate[1:],'-Destination','new reports','-SupersedeRevision','2','-CorrectionReason','correct answer']
            for args in (validate+['-Destination','new reports'],apply+['-Days','7'],apply[:-2],apply[:3],
                         apply+['--check'],validate+validate[1:],validate+['--audit-log-probe'],apply+['--validate-review']):
                result=launch(*args)
                self.assertEqual(result.returncode,1)
                self.assertNotIn('LOA-Licence.key',result.stderr)
            for letter,expected in [('b','Licence revoked'),('c','Licence validation could not be completed'),('a',None)]:
                (exe.parent/'LOA-Licence.key').write_text('loa_'+letter*64)
                for args,code,outcome in ((validate,0,'Validated'),(apply,2,'Blocked')):
                    result=launch(*args)
                    self.assertEqual(result.returncode,1 if expected else code,result.stdout+result.stderr)
                    self.assertIn(expected or outcome,result.stderr if expected else result.stdout)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(EXE.exists(), 'Launcher has not been implemented/built')
        self.root=Path(tempfile.mkdtemp(prefix='test-',dir=BUILD))
        self.install=self.root/'installed app'
        self.install.mkdir()
        self.exe=self.install/'M365-LOA.exe'
        shutil.copy2(EXE,self.exe)
        self.cwd=self.root/'caller with spaces'
        self.cwd.mkdir()
    def run_tool(self,*args,cwd=None,timeout=45):
        return subprocess.run([str(self.exe),*args],cwd=cwd or self.cwd,text=True,encoding='utf-8',capture_output=True,timeout=timeout)
    def result(self,run):
        self.assertEqual(run.returncode,0,run.stdout+run.stderr)
        lines=[s for s in run.stdout.splitlines() if s.startswith('FIXTURE:')]
        self.assertEqual(len(lines),1,run.stdout)
        data=json.loads(lines[0][8:])
        self.assertRegex(data['PowerShellVersion'], r'^\d+\.\d+\.\d+$')
        self.assertGreaterEqual(tuple(map(int,data['PowerShellVersion'].split('.'))), (7,7,0))
        return data
    def assert_clean(self,data):
        self.assertFalse(Path(data['Runtime']).exists(),data['Runtime'])
    def test_help_and_version_without_extracting(self):
        help=self.run_tool('--help')
        self.assertEqual(help.returncode,0,help.stderr)
        self.assertIn('remediation',help.stdout.lower())
        version=self.run_tool('--version')
        self.assertEqual(version.returncode,0)
        self.assertIn('2026.11.06',version.stdout)
    def test_legacy_fixture_rejects_review_and_mixed_modes(self):
        self.assertNotIn('--apply-review', self.run_tool('--help').stdout)
        for arguments in [('--apply-review','-ConsultantReviewFolder','private run','-Destination','new reports'),
                          ('--validate-review','-ConsultantReviewFolder','private run'),
                          ('--audit-log-probe','--validate-review'), ('-Days','7','--apply-review'),
                          ('--check','--apply-review'), ('-ConsultantReviewRoot','private run')]:
            result=self.run_tool(*arguments)
            self.assertNotEqual(result.returncode,0)
            self.assertFalse((self.install/'output').exists())

    def test_default_output_external_and_cleanup(self):
        run=self.run_tool()
        self.assertNotIn('Still running (elapsed ',run.stdout)
        data=self.result(run)
        self.assertEqual(Path(data['Output']).resolve(),(self.install/'output').resolve())
        self.assertTrue((Path(data['Output'])/'persistent.txt').exists())
        self.assertEqual(Path(data['Cwd']).resolve(),self.cwd.resolve())
        self.assert_clean(data)
    def test_no_readable_audit_scripts_extracted(self):
        data=self.result(self.run_tool())
        self.assertEqual(data['SourceFiles'],0,'Proprietary PowerShell was extracted to disk')
        self.assert_clean(data)
    def test_default_error_policy_matches_powershell_file_mode(self):
        run=self.run_tool('-EmitNonTerminatingError')
        self.assertEqual(run.returncode,0,run.stdout+run.stderr)
        self.assertIn('CONTINUED_AFTER_ERROR',run.stdout)
        self.assert_clean(self.result(run))
    def test_redirected_diagnostics_are_plain_text(self):
        run=self.run_tool('-EmitNonTerminatingError')
        self.assertEqual(run.returncode,0,run.stdout+run.stderr)
        self.assertIn('Synthetic nonterminating error',run.stderr)
        self.assertNotIn('#< CLIXML',run.stderr)
        self.assertNotIn('<Objs',run.stderr)
    def test_active_cancellation_exits_and_cleans(self):
        process=self.new_console(str(self.exe),'-DelaySeconds','20')
        try:
            deadline=time.monotonic()+15
            data=None
            while time.monotonic()<deadline and not (self.install/'output/persistent.txt').exists():
                self.assertIsNone(process.poll(),'Synthetic audit exited during startup')
                time.sleep(.1)
            while time.monotonic()<deadline:
                screen=self.console_action(process,'read')['text']
                match=re.search(r'FIXTURE:(\{.*?\})',screen)
                if match:
                    data=json.loads(match.group(1))
                    break
                time.sleep(.1)
            self.assertIsNotNone(data,'Synthetic audit did not start')
            self.console_action(process,'cancel')
            self.assertEqual(process.wait(timeout=15),130)
            self.assert_clean(data)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
    def test_heartbeat_during_silent_audit_wait(self):
        run=self.run_tool('-DelaySeconds','185',timeout=215)
        data=self.result(run)
        heartbeats=re.findall(r'Still running \(elapsed (\d+):(\d+):(\d+)\)',run.stdout)
        self.assertEqual(len(heartbeats),1,run.stdout)
        hours,minutes,seconds=map(int,heartbeats[0])
        elapsed=hours*3600+minutes*60+seconds
        self.assertGreaterEqual(elapsed,180)
        self.assertLess(elapsed,190)
        self.assertIn('waiting for the current operation to finish',run.stdout)
        self.assert_clean(data)
    def test_arguments_spaces_unicode_metacharacters_and_false_switch(self):
        literal='résumé with spaces; $(Write-Output hacked) & quote"end'
        data=self.result(self.run_tool('-OutputFolder','relative reports','-PriorReportPath',literal,'-SkipCompliance:false'))
        self.assertEqual(data['Prior'],literal)
        self.assertFalse(data['SkipCompliance'])
        self.assertEqual(Path(data['Output']).resolve(),(self.cwd/'relative reports').resolve())
        self.assert_clean(data)
    def test_connection_precedence_and_engagement(self):
        (self.install/'LOA-Connection.json').write_text('{"Marker":"exe"}')
        (self.cwd/'LOA-Connection.json').write_text('{"Marker":"cwd"}')
        (self.install/'LOA-Engagement.json').write_text('{"HourlyRateEUR":150}')
        data=self.result(self.run_tool())
        self.assertEqual(data['Connection'],'exe')
        self.assertEqual(data['Rate'],150)
        self.assertTrue((self.install/'LOA-Connection.json').exists())
        self.assert_clean(data)
    def test_caller_package_connection_and_readable_pricing_override(self):
        config=self.cwd/'M365-LOA-Audit-Package'
        config.mkdir()
        (config/'LOA-Connection.json').write_text('{"Marker":"package"}')
        (self.install/'data').mkdir()
        (self.install/'data/M365SkuPricing.csv').write_text('local pricing')
        data=self.result(self.run_tool())
        self.assertEqual(data['Connection'],'package')
        self.assertEqual(data['Pricing'],'local pricing')
        self.assert_clean(data)
    def test_nonzero_exit_code_cleanup(self):
        run=self.run_tool('-ExitCode','42')
        self.assertEqual(run.returncode,42,run.stdout+run.stderr)
        data=json.loads(next(s[8:] for s in run.stdout.splitlines() if s.startswith('FIXTURE:')))
        self.assert_clean(data)
    def test_concurrent_runtime_isolation(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            runs=list(pool.map(lambda i:self.run_tool('-DelaySeconds','2','-OutputFolder',str(self.root/f'concurrent-output-{i}')),range(2)))
        data=[self.result(r) for r in runs]
        self.assertNotEqual(data[0]['Runtime'],data[1]['Runtime'])
        for row in data:self.assert_clean(row)
    def test_probe_mode_argument_forwarding(self):
        data=self.result(self.run_tool('--audit-log-probe','-Days','30'))
        self.assertEqual(data['Days'],30)
        self.assertEqual(data['Mode'],'probe')
        self.assert_clean(data)
    def test_cleanup_does_not_follow_junction(self):
        outside=self.root/'must remain'
        outside.mkdir()
        sentinel=outside/'customer-data.txt'
        sentinel.write_text('keep')
        data=self.result(self.run_tool('-JunctionTarget',str(outside)))
        self.assertEqual(sentinel.read_text(),'keep')
        self.assert_clean(data)
    def new_console(self, *command):
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        return subprocess.Popen(command, cwd=self.cwd, creationflags=subprocess.CREATE_NEW_CONSOLE,
                                startupinfo=startup, close_fds=True)
    def console_action(self, process, action):
        output = self.root / ('console-' + action + '.json')
        helper = subprocess.run([sys.executable, str(BUILD/'console-session-helper.py'),
                                 str(process.pid), action, str(output)],
                                creationflags=subprocess.DETACHED_PROCESS, capture_output=True,
                                text=True, timeout=10)
        self.assertEqual(helper.returncode, 0, helper.stdout + helper.stderr)
        return json.loads(output.read_text(encoding='utf-8'))
    def wait_for_console_prompt(self, process, success):
        deadline = time.monotonic() + 15
        if success:
            while time.monotonic() < deadline and not (self.install/'output/persistent.txt').exists():
                if process.poll() is not None:
                    self.fail('Standalone audit exited before the user closed its window')
                time.sleep(.1)
        else:
            time.sleep(.5)  # Observe startup failure after console ownership has been captured.
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self.fail('Standalone audit exited before the user closed its window')
            text = self.console_action(process, 'read')['text']
            if 'Press Enter to close this window.' in text:
                return text
            time.sleep(.1)
        self.fail('The finished audit did not show its close prompt')
    def test_standalone_console_waits_after_success_and_cleans_before_wait(self):
        process = self.new_console(str(self.exe))
        try:
            text = self.wait_for_console_prompt(process, success=True)
            data = json.loads(re.search(r'FIXTURE:(\{.*?\})', text).group(1))
            self.assert_clean(data)
            time.sleep(.3)
            self.assertIsNone(process.poll(), 'Window must remain open until dismissed')
            self.console_action(process, 'enter')
            self.assertEqual(process.wait(timeout=10), 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
    def test_standalone_console_keeps_startup_errors_visible(self):
        payload = (BUILD/'fixture-launcher/payload.bin').read_bytes()
        binary = bytearray(self.exe.read_bytes())
        offset = binary.find(payload)
        self.assertGreaterEqual(offset, 0)
        binary[offset + len(payload) - 1] ^= 1
        self.exe.write_bytes(binary)
        process = self.new_console(str(self.exe))
        try:
            text = self.wait_for_console_prompt(process, success=False)
            self.assertIn('LOA package integrity check failed', text)
            self.console_action(process, 'enter')
            self.assertEqual(process.wait(timeout=10), 1)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
    def test_inherited_console_returns_without_pause(self):
        output = self.root/'inherited-result.json'
        process = self.new_console(sys.executable, str(BUILD/'console-session-helper.py'),
                                   'inherited', str(self.exe), str(output))
        try:
            self.assertEqual(process.wait(timeout=20), 0)
            self.assertEqual(json.loads(output.read_text())['exit_code'], 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
    def test_tampered_encrypted_payload_rejected(self):
        payload=(BUILD/'fixture-launcher/payload.bin').read_bytes()
        binary=bytearray(self.exe.read_bytes())
        offset=binary.find(payload)
        self.assertGreaterEqual(offset,0,'Embedded fixture payload not found')
        binary[offset+len(payload)-1]^=1
        self.exe.write_bytes(binary)
        run=self.run_tool('--check')
        self.assertNotEqual(run.returncode,0)
        self.assertIn('integrity',run.stderr.lower())
    def test_prestart_cancellation_does_not_start_audit(self):
        harness=BUILD/'cancel-publish/TestCancellation.dll'
        self.assertTrue(harness.exists(),'Cancellation harness must be built first')
        result=subprocess.run(['dotnet',str(harness)],cwd=self.cwd,text=True,encoding='utf-8',capture_output=True,timeout=45)
        self.assertEqual(result.returncode,130,result.stdout+result.stderr)
        self.assertNotIn('FIXTURE:',result.stdout,'Cancelled startup must not execute any audit code')

if __name__=='__main__':unittest.main(verbosity=2)
