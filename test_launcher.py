from pathlib import Path
import concurrent.futures, json, os, re, shutil, subprocess, sys, tempfile, time, unittest

BUILD = Path(__file__).resolve().parent
EXE = BUILD/'fixture-publish/M365-LOA.exe'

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
