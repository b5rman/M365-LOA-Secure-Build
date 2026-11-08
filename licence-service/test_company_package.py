from pathlib import Path
import hashlib,json,tempfile,unittest,zipfile
from company_package import read_base,prepare,BASE_FILES,PREFIX

class CompanyPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent);self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
    def base(self,extra=None):
        files={n:('fixture '+n).encode() for n in BASE_FILES-{'SHA256SUMS.txt'}}
        files['RELEASE.json']=json.dumps({'product':'M365-LOA Secure','version':'0.9.233','licensing':{'mode':'online-every-audit'}}).encode()
        files['README.md']=b'## Licence key required\n\nPlace the separately supplied key. The key is deliberately excluded from the ZIP.'
        files['INSTRUCTIONS.html']=b'<section><h2 id="licence-key-required">Licence key required</h2><p>Place the separately supplied key. The key is deliberately excluded from the ZIP.</p></section>'
        files['SHA256SUMS.txt']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(files.items())).encode()
        if extra:files.update(extra)
        path=self.root/'base.zip'
        with zipfile.ZipFile(path,'w') as z:
            for name,data in files.items():z.writestr(PREFIX+name,data)
        (self.root/'COMPLETE.json').write_text(json.dumps({'zip_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'files':8}))
        return path
    def test_package_has_only_company_files_and_correct_checksums(self):
        source=self.base();before=source.read_bytes();key='loa_'+'a'*64
        result=prepare(source,self.root/'package','Easi','12345678-1234-4123-8123-123456789abc',key,None)
        self.assertEqual(source.read_bytes(),before)
        with zipfile.ZipFile(result['pendingZip']) as z:
            self.assertEqual(set(z.namelist()),{PREFIX+n for n in (BASE_FILES-{'RELEASE.json','LICENSE'})|{'LOA-Licence.key'}})
            self.assertEqual(z.read(PREFIX+'LOA-Licence.key'),(key+'\n').encode())
            self.assertNotIn(PREFIX+'COMPANY-LICENCE.json',z.namelist());self.assertEqual(result['companyMetadata']['company'],'Easi');self.assertNotIn(key,json.dumps(result));self.assertEqual(result['files'],7);self.assertNotIn(PREFIX+'LICENSE',z.namelist());self.assertNotIn(PREFIX+'RELEASE.json',z.namelist());self.assertEqual(result['releaseMetadata']['version'],'0.9.233')
            self.assertNotIn(b'deliberately excluded',z.read(PREFIX+'README.md'))
            for row in z.read(PREFIX+'SHA256SUMS.txt').decode().splitlines():
                digest,name=row.split('  ',1);self.assertEqual(digest,hashlib.sha256(z.read(PREFIX+name)).hexdigest())
    def test_customer_files_are_rejected(self):
        with self.assertRaises(ValueError):read_base(self.base({'customer.pfx':b'secret'}))
    def test_changed_zip_receipt_rejected(self):
        source=self.base();source.write_bytes(source.read_bytes()+b'tamper')
        with self.assertRaisesRegex(ValueError,'receipt'):read_base(source)
    def test_duplicate_zip_entry_rejected_even_with_updated_outer_hash(self):
        source=self.base()
        with zipfile.ZipFile(source,'a') as z:z.writestr(PREFIX+'README.md',b'duplicate')
        (self.root/'COMPLETE.json').write_text(json.dumps({'zip_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'files':8}))
        with self.assertRaises(ValueError):read_base(source)
    def test_bad_key_or_company_rejected_before_output(self):
        source=self.base()
        for company,key in [('Easi','bad'),('','loa_'+'a'*64)]:
            with self.assertRaises(ValueError):prepare(source,self.root/'out',company,'12345678-1234-4123-8123-123456789abc',key,None)
        self.assertFalse((self.root/'out').exists())

if __name__=='__main__':unittest.main()
