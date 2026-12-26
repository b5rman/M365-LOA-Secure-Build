from pathlib import Path
import hashlib,json,tempfile,unittest,zipfile,subprocess,sys,shutil,os
from company_package import read_base,prepare,BASE_FILES,PREFIX

class CompanyPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent);self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
    def base(self,extra=None):
        files={n:('fixture '+n).encode() for n in BASE_FILES-{'SHA256SUMS.txt'}}
        files['RELEASE.json']=json.dumps({'product':'M365-LOA Secure','version':'0.9.233','licensing':{'mode':'online-every-audit'}}).encode()
        files['README.md']=b'## Licence key required\n\nPlace the separately supplied key. An internet connection is required when starting an audit. The key is deliberately excluded from the ZIP.'
        files['INSTRUCTIONS.html']=b'<section><h2 id="licence-key-required">Licence key required</h2><p>Place the separately supplied key. An internet connection is required when starting an audit. The key is deliberately excluded from the ZIP.</p></section>'
        files['SHA256SUMS.txt']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(files.items())).encode()
        if extra:files.update(extra)
        path=self.root/'base.zip'
        with zipfile.ZipFile(path,'w') as z:
            for name,data in files.items():z.writestr(PREFIX+name,data)
        (self.root/'COMPLETE.json').write_text(json.dumps({'zip_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'files':8}))
        return path
    def custom_base(self):
        source=self.base();release_root=self.root/'custom releases'
        target=release_root/'published'/'release-1';target.mkdir(parents=True)
        shutil.move(str(source),target/'M365-LOA-Secure.zip')
        shutil.move(str(self.root/'COMPLETE.json'),target/'COMPLETE.json')
        return release_root,target/'M365-LOA-Secure.zip'
    def inspect_cli(self,*args):
        return subprocess.run([sys.executable,str(Path(__file__).parent/'company_package.py'),'inspect',*map(str,args)],capture_output=True,text=True)
    def test_custom_root_accepts_explicit_zip_and_discovers_latest(self):
        release_root,source=self.custom_base()
        older=release_root/'published'/'older-release';shutil.copytree(source.parent,older)
        os.utime(older,ns=(1_000_000_000,1_000_000_000));os.utime(source.parent,ns=(2_000_000_000,2_000_000_000))
        for extra,expected in [([],source),(['--release-zip',older/source.name],older/source.name)]:
            result=self.inspect_cli('--release-root',release_root,*extra)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(Path(json.loads(result.stdout)['sourceZip']),expected)
        source.write_bytes(source.read_bytes()+b'tamper')
        result=self.inspect_cli('--release-root',release_root)
        self.assertNotEqual(result.returncode,0)  # Do not silently choose the older release.
        self.assertIn('receipt',result.stderr)
    def test_custom_root_rejects_outside_zip_and_tampered_receipt(self):
        release_root,source=self.custom_base()
        outside=self.base()
        result=self.inspect_cli('--release-root',release_root,'--release-zip',outside)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('published directory',result.stderr)
        source.write_bytes(source.read_bytes()+b'tamper')
        result=self.inspect_cli('--release-root',release_root,'--release-zip',source)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('receipt',result.stderr)
    @unittest.skipUnless(sys.platform=='win32','Windows junction validation')
    def test_custom_root_and_explicit_zip_reject_junction_paths(self):
        release_root,source=self.custom_base();alias=self.root/'alias'
        subprocess.run(['cmd','/c','mklink','/J',str(alias),str(release_root)],check=True,capture_output=True)
        try:
            for args in [('--release-root',alias),('--release-root',release_root,'--release-zip',alias/'published/release-1/M365-LOA-Secure.zip')]:
                result=self.inspect_cli(*args)
                self.assertNotEqual(result.returncode,0)
                self.assertIn('Linked paths',result.stderr)
        finally:alias.rmdir()
    @unittest.skipUnless(sys.platform=='win32','Windows junction validation')
    def test_prepare_ignores_unused_default_release_root(self):
        release_root,source=self.custom_base()
        copied=self.root/'tool'/'licence-service';copied.mkdir(parents=True)
        script=copied/'company_package.py';shutil.copyfile(Path(__file__).parent/'company_package.py',script)
        alias=copied.parent/'releases'
        subprocess.run(['cmd','/c','mklink','/J',str(alias),str(release_root)],check=True,capture_output=True)
        try:
            key=self.root/'synthetic.key';key.write_text('loa_'+'a'*64)
            request=self.root/'request.json';request.write_text(json.dumps({'sourceZip':str(source),'output':str(self.root/'package'),'company':'Fixture','licenceId':'12345678-1234-4123-8123-123456789abc','keyFile':str(key),'expiresAt':None}))
            result=subprocess.run([sys.executable,str(script),'prepare','--request-file',str(request)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
        finally:alias.rmdir()
    def test_powershell_wrapper_forwards_release_root(self):
        harness=self.root/'wrapper.ps1'
        harness.write_text(r'''param($wrapper)
$ErrorActionPreference='Stop'
function node { $args | ConvertTo-Json -Compress; $global:LASTEXITCODE=0 }
& $wrapper -Company 'Fixture' -ReleaseRoot 'C:\fixture releases'
''',encoding='utf-8')
        result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(Path(__file__).parent/'New-CompanyPackage.ps1')],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        args=json.loads(result.stdout)
        self.assertEqual(args[args.index('--release-root')+1],r'C:\fixture releases')
    def test_powershell_wrapper_preserves_positional_expiry(self):
        harness=self.root/'positional.ps1'
        harness.write_text(r"""param($wrapper)
$ErrorActionPreference='Stop'
function node { $args | ConvertTo-Json -Compress; $global:LASTEXITCODE=0 }
& $wrapper 'Fixture' 'fixture-id' 'C:\fixture.zip' '2099-01-01T00:00:00Z'
""",encoding='utf-8')
        result=subprocess.run(['pwsh','-NoProfile','-File',str(harness),str(Path(__file__).parent/'New-CompanyPackage.ps1')],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        args=json.loads(result.stdout)
        self.assertIn('--expires-at',args)
        self.assertEqual(args[args.index('--expires-at')+1],'2099-01-01T00:00:00Z')
        self.assertNotIn('--release-root',args)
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
    def test_derived_guide_variants_and_inconsistent_metadata(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        try:
            from test_release_licence import guide_zip,check_guide
        finally:
            sys.path.pop(0)
        from company_package import validate_guides
        for review in (False,True):
            folder=self.root/str(review)
            source=guide_zip(folder,review)
            files,release,_=read_base(source)
            result=prepare(source,folder/'package','Example','12345678-1234-4123-8123-123456789abc','loa_'+'a'*64,None)
            check_guide(self,result['pendingZip'],review,True)
            with self.assertRaises(ValueError):
                validate_guides(files,dict(release,capabilities={'consultantReview':{'version':2}}))
            if not review:
                validate_guides(files,{})
                registry=Path(__file__).resolve().parents[1]/'release-assets/legacy-contracts.json'
                versions=json.loads(registry.read_bytes())['commits'].values()
                for value in ['loa-runtime-v1']+['legacy-'+row['version'] for row in versions]:
                    validate_guides(files,{'runtime_contract':value})
                for value in ('loa-runtime-v3','legacy-0.9.999',None,'',[],{}):
                    with self.subTest(contract=value),self.assertRaisesRegex(ValueError,'contract'):
                        validate_guides(files,{'runtime_contract':value})
            if review:
                for version in (0,2,True,None):
                    with self.assertRaises(ValueError):
                        validate_guides(files,dict(release,review_menu_version=version))
                with self.assertRaises(ValueError):
                    validate_guides(files,{k:v for k,v in release.items() if k!='review_menu_version'})
                with self.assertRaises(ValueError):
                    validate_guides(files,{'runtime_contract':'loa-runtime-v1'})
                page=files['INSTRUCTIONS.html']
                files['INSTRUCTIONS.html']=page.replace(b'href="#run"',b'href="#swap"').replace(b'href="#open-the-reports"',b'href="#run"').replace(b'href="#swap"',b'href="#open-the-reports"')
                with self.assertRaisesRegex(ValueError,'navigation'):
                    validate_guides(files,release)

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
