from pathlib import Path
import json, re, shutil, subprocess, tempfile, unittest
from scripts.check_launcher import compile_launcher

ROOT=Path(__file__).resolve().parent
class LauncherCompileTests(unittest.TestCase):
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
