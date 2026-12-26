from pathlib import Path
import json, os, re, shutil, subprocess, tempfile, unittest
from scripts.check_launcher import compile_launcher
from secure_release import POWERSHELL_PROBE

ROOT=Path(__file__).resolve().parent
class LauncherCompileTests(unittest.TestCase):
    def test_selects_first_stable_compatible_machine_installation(self):
        with tempfile.TemporaryDirectory(prefix='loa-version-select-') as scratch:
            assembly=compile_launcher(ROOT,Path(scratch)/'build')
            root = Path(scratch)/'PowerShell'
            for name in ('7', '7.7', '8', 'Scripts'):
                (root/name).mkdir(parents=True)
                (root/name/'pwsh.exe').touch()
            harness=r'''
$ErrorActionPreference='Stop'
$type=[Reflection.Assembly]::LoadFrom($env:LOA_TEST_ASSEMBLY).GetType('Program')
$method=$type.GetMethod('SelectPowerShell',[Reflection.BindingFlags]'Static,NonPublic')
$versions=@{'7'='7.6.4'; '7.7'='7.7.0'; '8'='8.0.0-rc.2'}
$probe=[Func[string,int,bool]]{
    param($path,$timeout)
    $folder=[IO.DirectoryInfo]::new([IO.Path]::GetDirectoryName($path)).Name
    if (!$versions.ContainsKey($folder)) { throw "Unexpected candidate $folder" }
    if ($timeout -le 0 -or $timeout -gt 10000) { throw 'Unbounded probe' }
    return $versions[$folder] -in '7.7.0','7.8.0'
}
$actual=$type.GetField('PowerShellProbe',[Reflection.BindingFlags]'Static,NonPublic').GetRawConstantValue()
if ($actual -cne $env:LOA_TEST_PROBE) { throw 'Builder and launcher version requirements differ' }
function Select-HostPath { $method.Invoke($null,@($env:LOA_TEST_ROOT,$probe)) }
if ((Select-HostPath) -ne (Join-Path $env:LOA_TEST_ROOT '7.7/pwsh.exe')) { throw 'Older host selected' }
$versions['7.7']='7.7.0-preview.1'
try { Select-HostPath; throw 'Insufficient or preview host accepted' }
catch { if ($_.Exception.GetBaseException().Message -notlike 'Install stable PowerShell 7.7*') { throw } }
$versions['7']='7.8.0'
if ((Select-HostPath) -ne (Join-Path $env:LOA_TEST_ROOT '7/pwsh.exe')) { throw 'Standard installation skipped' }
'''
            env={**os.environ,'LOA_TEST_ASSEMBLY':str(assembly),'LOA_TEST_ROOT':str(root),'LOA_TEST_PROBE':POWERSHELL_PROBE}
            result=subprocess.run(['pwsh','-NoProfile','-NonInteractive','-Command',harness],capture_output=True,text=True,timeout=60,env=env)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_interactive_review_menu(self):
        with tempfile.TemporaryDirectory(prefix='loa-menu-') as scratch:
            assembly=compile_launcher(ROOT,Path(scratch)/'build')
            root=Path(scratch)/'private reviews'
            folder=root/('a'*32)
            folder.mkdir(parents=True)
            (folder/'ConsultantReview.xlsx').touch()
            (root/('B'*32)).mkdir()
            (root/('B'*32)/'ConsultantReview.xlsx').touch()
            (root/'unrelated').mkdir()
            (root/'unrelated/ConsultantReview.xlsx').touch()
            harness=r'''
$ErrorActionPreference='Stop'
$type=[Reflection.Assembly]::LoadFrom($env:LOA_TEST_ASSEMBLY).GetType('Program')
$method=$type.GetMethod('ReviewMenu',[Reflection.BindingFlags]'Static,NonPublic')
$calls=[Collections.Generic.List[string]]::new()
$run=[Func[string[],int]]{
    param($cmd)
    $calls.Add(($cmd -join '|'))
    if ($cmd[0] -eq '--validate-review') { return $validation }
    return 0
}
function Test-Choice($lines,$validation,$expected,$code=0) {
    $calls.Clear()
    [Console]::SetIn([IO.StringReader]::new($lines))
    $result=$method.Invoke($null,@([Func[string]]{return $env:LOA_TEST_ROOT},$run))
    if ($result -ne $code -or ($calls -join ';') -cne $expected) { throw "Unexpected menu result $result / $calls" }
}
$root=$env:LOA_TEST_ROOT
# Directory enumeration expands the runner account's short TEMP aliases.
$folder=[IO.DirectoryInfo]::new((Join-Path $root ('a'*32))).FullName
$validate="--validate-review|-ConsultantReviewFolder|$folder"
$apply="--apply-review|-ConsultantReviewFolder|$folder|-Destination|$root-reviewed-$('a'*32)"
$scope=$type.GetMethod('DefaultReviewRoot',[Reflection.BindingFlags]'Static,NonPublic')
$config=Join-Path $root 'connection.json'
function Get-QueueRoot($tenant) {
    @{TenantId=$tenant} | ConvertTo-Json | Set-Content -LiteralPath $config -Encoding utf8BOM
    $scope.Invoke($null,@([string]$config))
}
foreach ($bad in '[]','null','"customer"','42','true') {
    Set-Content -LiteralPath $config -Value $bad
    try { $scope.Invoke($null,@([string]$config)); throw 'Expected a recoverable configuration error' }
    catch { if ($_.Exception.GetBaseException() -isnot [IO.InvalidDataException]) { throw } }
}
$id=[guid]::NewGuid().ToString()
$first=Get-QueueRoot $id
if ($first -ne (Get-QueueRoot $id.ToUpperInvariant()) -or $first -eq (Get-QueueRoot ([guid]::NewGuid().ToString()))) {
    throw 'Customer queues not separated'
}
Test-Choice 'q' 0 ''
Test-Choice '' 0 ''
Test-Choice "bad`n1" 0 "-ConsultantReviewRoot|$root"
Test-Choice '3' 0 '--check'
Test-Choice '4' 0 '-OutputProfile|Secure'
Test-Choice "2`n2`nq" 0 ''
Test-Choice "2`n1`ny" 130 $validate 130
Test-Choice "2`n1`ny" 2 $validate 2
Test-Choice "2`n1`ny" 1 $validate 1
Test-Choice "2`n1`nn" 0 $validate
Test-Choice "2`n1" 0 $validate
Test-Choice "2`n1`nc`n0`nReason" 0 $validate 1
Test-Choice "2`n1`nc`n2`n-invalid" 0 $validate 1
Test-Choice "2`n1`nc`n2`nReason`nn" 0 $validate
Test-Choice "2`n1`ny" 0 "$validate;$apply"
Test-Choice "2`n1`nc`n2`nUpdated evidence`ny" 0 "$validate;$apply|-SupersedeRevision|2|-CorrectionReason|Updated evidence"
'''
            env={**os.environ,'LOA_TEST_ASSEMBLY':str(assembly),'LOA_TEST_ROOT':str(root)}
            result=subprocess.run(['pwsh','-NoProfile','-NonInteractive','-Command',harness],
                                  capture_output=True,text=True,timeout=60,env=env)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_runtime_version_probe(self):
        for version, expected in [('7.6.4',1), ('7.7.0-preview.2',1), ('7.7.0',77), ('8.0.0',77)]:
            with self.subTest(version=version):
                command = f"$PSVersionTable.PSVersion = [semver]'{version}'; " + POWERSHELL_PROBE
                result = subprocess.run(['pwsh','-NoProfile','-NonInteractive','-Command',command],timeout=10)
                self.assertEqual(result.returncode, expected)

    def test_actual_launcher_compiles_and_help_runs_without_customer_data(self):
        with tempfile.TemporaryDirectory(prefix='loa-launcher-check-') as scratch:
            assembly=compile_launcher(ROOT,Path(scratch)/'build')
            result=subprocess.run(['dotnet',str(assembly),'--help'],capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('M365',result.stdout)
    def test_invalid_launcher_source_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix='loa-launcher-invalid-') as scratch:
            root=Path(scratch)/'source';(root/'launcher').mkdir(parents=True)
            for name in ['Program.cs','Launcher.csproj']:
                shutil.copyfile(ROOT/'launcher'/name,root/'launcher'/name)
            source=root/'launcher/Program.cs'
            source.write_text(source.read_text(encoding='utf-8')+'\nTHIS IS INVALID CSHARP\n',encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError,'Launcher compilation failed'):
                compile_launcher(root,Path(scratch)/'build')
class PrerequisiteGuidanceTests(unittest.TestCase):
    def run_check(self, missing):
        # Execute the production PowerShell command with controlled module discovery.
        # Only discovery is substituted: output, branching and exit codes are real.
        source = (ROOT/'launcher/Program.cs').read_text(encoding='utf-8')
        method = source.split('private static int CheckPrerequisites(', 1)[1]
        command = method.split('start.ArgumentList.Add("-Command");', 1)[1]
        command = command.split('using Process check', 1)[0]
        literals = re.findall(r'"(?:[^"\\]|\\.)*"', command)
        script = ''.join(json.loads(value) for value in literals)
        absent = ','.join("'" + name + "'" for name in missing)
        discovery = (
            "$absent = @(" + absent + "); "
            "function Get-Module { param([switch]$ListAvailable, [string]$Name) "
            "if ($Name -notin $absent) { [pscustomobject]@{Name=$Name} } }; "
            "function Install-Module { throw 'The check must never install modules' }; "
        )
        return subprocess.run(['pwsh', '-NoProfile', '-NonInteractive', '-Command',
                               discovery + script], capture_output=True, text=True, timeout=30)

    def test_missing_required_modules_show_only_their_install_commands(self):
        result = self.run_check(['Microsoft.Graph.Reports', 'ImportExcel'])
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('Install-Module Microsoft.Graph.Reports -Scope CurrentUser', result.stdout)
        self.assertIn('Install-Module ImportExcel -Scope CurrentUser', result.stdout)
        self.assertNotIn('Install-Module Microsoft.Graph.Users', result.stdout)
        self.assertIn('same launcher path with --check', result.stdout)
        self.assertNotIn(r'.\M365-LOA.exe --check', result.stdout)

    def test_optional_exchange_module_shows_install_command_without_failing(self):
        result = self.run_check(['ExchangeOnlineManagement'])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Install-Module ExchangeOnlineManagement -RequiredVersion 3.7.2 -Scope CurrentUser', result.stdout)
        self.assertIn('same launcher path with --check', result.stdout)
        self.assertNotIn(r'.\M365-LOA.exe --check', result.stdout)
        self.assertIn('No tenant connection was made.', result.stdout)

    def test_installed_modules_need_no_installation_guidance(self):
        result = self.run_check([])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Required modules: OK', result.stdout)
        self.assertNotIn('Install-Module', result.stdout)
        self.assertIn('No tenant connection was made.', result.stdout)

if __name__=='__main__':unittest.main()
