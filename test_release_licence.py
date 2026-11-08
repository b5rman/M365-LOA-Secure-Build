import unittest, tempfile, json, base64
from pathlib import Path
from release_licence import apply_licence_contract

class LicenceReleaseTests(unittest.TestCase):
    def test_gate_precedes_runtime_and_fixture_bypass_is_build_only(self):
        with tempfile.TemporaryDirectory() as temp:
            build=Path(temp)/'build'; (build/'launcher').mkdir(parents=True)
            source=Path(__file__).resolve().parent
            tool=Path(temp)/'tool'; (tool/'licence-service/native').mkdir(parents=True)
            (tool/'licence-service/native/LicenceClient.cs').write_bytes((source/'licence-service/native/LicenceClient.cs').read_bytes())
            (tool/'licence-service/client-config.json').write_text(json.dumps({'version':1,'endpoint':'https://example.invalid/v1/validate','publicKeySpki':base64.b64encode(bytes(91)).decode()}))
            for name in ['launcher/Program.cs','pack.py','COLLEAGUE-README.md','render-instructions.py']:
                (build/name).write_text((source/name).read_text(encoding='utf-8-sig'),encoding='utf-8')
            apply_licence_contract(tool,build)
            program=(build/'launcher/Program.cs').read_text()
            self.assertLess(program.index('if (!check) LicenceClient.Require'),program.index('using MemoryStream plaintext'))
            self.assertLess(program.index('if (cancelled) throw new OperationCanceledException();'),program.index('if (!check) LicenceClient.Require'))
            self.assertIn('--licence-check',program)
            self.assertIn('internal static class LicenceClient',program)
            self.assertNotIn('SIGNING_JWK',program)
            pack=(build/'pack.py').read_text()
            self.assertIn('if fixture or report_fixture:',pack)
            self.assertIn('LicenceClient.Require',pack)
            self.assertIn('LOA-Licence.key',(build/'COLLEAGUE-README.md').read_text(encoding='utf-8'))
    def test_missing_configuration_fails_before_mutation(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(Exception):apply_licence_contract(Path(temp),Path(temp))

if __name__=='__main__':unittest.main()
