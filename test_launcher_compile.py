from pathlib import Path
import shutil, subprocess, tempfile, unittest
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
if __name__=='__main__':unittest.main()
