from pathlib import Path
import runpy,subprocess,tempfile,unittest
from unittest.mock import patch

class LiveGateTests(unittest.TestCase):
    def run_gate(self,last_error):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root=Path(tmp);(root/'release-publish').mkdir();(root/'release-publish/M365-LOA.exe').write_bytes(b'fixture')
            calls=[]
            def invoke(args,**kwargs):
                calls.append(args)
                error='LOA-Licence.key is required' if len(calls)<=3 else last_error
                return subprocess.CompletedProcess(args,1,'',error)
            script=Path(__file__).parent/'verify-licence-gate.py'
            with patch('sys.argv',[str(script),str(root)]),patch('subprocess.run',side_effect=invoke):runpy.run_path(str(script),run_name='__main__')
            self.assertEqual(len(calls),4)
            self.assertEqual(list(root.glob('licence-verification-*')),[])
    def test_signed_unknown_decision_passes(self):self.run_gate('Licence key not recognised.')
    def test_wrong_key_or_network_failure_blocks_publication(self):
        for message in ['Licence response could not be verified.','Licence service unavailable.']:
            with self.subTest(message=message),self.assertRaisesRegex(RuntimeError,'authenticate'):self.run_gate(message)

if __name__=='__main__':unittest.main()
