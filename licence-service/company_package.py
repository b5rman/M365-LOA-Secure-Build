"""Prepare a company distribution from a verified, key-free Secure release."""
from pathlib import Path
import argparse,datetime,hashlib,json,re,stat,sys,unicodedata,uuid,zipfile

BASE_FILES={'M365-LOA.exe','README.md','INSTRUCTIONS.html','LICENSE','App registration/LOA-App-Registration-Setup.ps1','data/M365SkuPricing.csv','RELEASE.json','SHA256SUMS.txt'}
PREFIX='M365-LOA-Secure/'
def digest(data):return hashlib.sha256(data).hexdigest()
def no_links(path):
    path=Path(path).absolute()
    for part in [path,*path.parents]:
        if part.is_symlink() or part.is_junction():raise ValueError('Linked paths are not supported')
REVIEW={'version':1,'privateSchema':1,'module':'modules/ConsultantReview.psm1'}
AUDIT_CONNECTION='An internet connection is required when starting an audit.'
REVIEW_CONNECTION='An internet connection is required for each audit, review validation and Apply.'

def unique_fields(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('Duplicate release field: '+key)
        result[key]=value
    return result

def validate_guides(files,release):
    review='capabilities' in release
    menu='review_menu_version' in release
    if menu and (not review or type(release['review_menu_version']) is not int or release['review_menu_version']!=1):
        raise ValueError('Unsupported review menu version')
    if review:
        caps=release['capabilities']
        if (caps!={'consultantReview':REVIEW}
                or any(type(caps['consultantReview'][key]) is not int for key in ('version','privateSchema'))
                or release.get('runtime_contract')!='loa-runtime-v2'):
            raise ValueError('Unsupported review capability')
    elif release.get('runtime_contract')=='loa-runtime-v2':
        raise ValueError('Missing review capability')
    elif release.get('runtime_contract','loa-runtime-v1') not in (
            'loa-runtime-v1','legacy-0.9.233','legacy-0.9.235'):
        raise ValueError('Unsupported runtime contract')
    for name in ('README.md','INSTRUCTIONS.html'):
        text=files[name].decode('utf-8')
        required={'Review queue':review, REVIEW_CONNECTION:review, 'Start new assessment':menu,
                  'Continue an existing review':menu, 'ConsultantReview.xlsx':review}
        for command in ('-ConsultantReviewRoot','--validate-review','--apply-review'):
            required[command]=review and not menu
        for anchor,expected in required.items():
            if text.count(anchor)!=expected:
                raise ValueError('Guide disagrees with review capability: '+name)
        heading='## Licence key required' if name=='README.md' else '<h2 id="licence-key-required">Licence key required</h2>'
        if text.count(heading)!=1:raise ValueError('Guide licence section changed')
        if text.count(AUDIT_CONNECTION)!=int(not review):
            raise ValueError('Guide has inconsistent licence wording: '+name)
    if review:
        html=files['INSTRUCTIONS.html'].decode('utf-8')
        tabs=re.findall(r'<a class="tab-btn[^"]*" href="#([^"]+)"[^>]*>([^<]+)</a>',html)
        expected_tabs=[('overview','Overview'),('prerequisites','Prerequisites'),
                  ('customer-app-registration','App registration'),('required-enable-power-bi-admin-api-access','Power BI access'),
                  ('required-import-the-customer-certificate-before-running-an-audit','Certificate'),
                  ('run','Run audit'),('open-the-reports','Reports'),('licence-key-required','Licence')]
        if menu:
            expected_tabs[5:7]=[('run','Run assessment'),('consultant-review','Consultant review'),
                                ('open-the-reports','Customer reports')]
        if tabs!=expected_tabs:
            raise ValueError('Guide navigation changed')

def read_base(source):
    source=Path(source);no_links(source);no_links(source.parent/'COMPLETE.json')
    receipt=json.loads((source.parent/'COMPLETE.json').read_text(encoding='utf-8-sig'))
    if source.stat().st_size>128*1024*1024:raise ValueError('Release ZIP exceeds size limit')
    raw=source.read_bytes()
    if receipt.get('zip_sha256')!=digest(raw) or receipt.get('files')!=8:raise ValueError('Release receipt does not match ZIP')
    with zipfile.ZipFile(source) as z:
        entries=z.infolist()
        if len(entries)!=8 or {e.filename for e in entries}!={PREFIX+n for n in BASE_FILES}:raise ValueError('Unexpected or duplicate release ZIP files')
        if sum(e.file_size for e in entries)>128*1024*1024 or any(stat.S_ISLNK(e.external_attr>>16) for e in entries):raise ValueError('Unsupported release ZIP entries')
        files={name:z.read(PREFIX+name) for name in BASE_FILES}
    expected={name:digest(data) for name,data in files.items() if name!='SHA256SUMS.txt'}
    rows=[line.split('  ',1) for line in files['SHA256SUMS.txt'].decode('utf-8').splitlines()]
    if len(rows)!=len(expected) or any(len(r)!=2 for r in rows) or {r[1]:r[0] for r in rows}!=expected:raise ValueError('Release file hashes do not match')
    release=json.loads(files['RELEASE.json'],object_pairs_hook=unique_fields)
    if not isinstance(release,dict) or not isinstance(release.get('licensing'),dict):raise ValueError('Invalid release metadata')
    if release.get('product')!='M365-LOA Secure' or release.get('licensing',{}).get('mode')!='online-every-audit' or not re.fullmatch(r'\d+\.\d+\.\d+',release.get('version','')):raise ValueError('Choose a completed licensed Secure release')
    validate_guides(files,release)
    return files,release,digest(raw)

def prepare(source,out,company,licence_id,key,expires_at,*,reserved=False):
    if not isinstance(company,str) or not company.strip() or len(company)>200 or any(ord(c)<32 or ord(c)==127 for c in company):raise ValueError('Invalid company name')
    if not re.fullmatch(r'loa_[a-f0-9]{64}',key):raise ValueError('Invalid licence key format')
    if str(uuid.UUID(licence_id))!=licence_id:raise ValueError('Invalid licence ID')
    files,release,source_hash=read_base(source)
    out=Path(out);no_links(out)
    if reserved:
        if not out.is_dir() or any(out.iterdir()):raise ValueError('Reserved package directory must be empty')
    else:
        out.mkdir(parents=True,exist_ok=False)
    metadata={'company':company.strip(),'licenceId':licence_id,'expiresAt':expires_at,'createdUtc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sourceZipSha256':source_hash,'releaseVersion':release['version']}
    files['LOA-Licence.key']=(key+'\n').encode('utf-8')
    connection=REVIEW_CONNECTION if 'capabilities' in release else AUDIT_CONNECTION
    for name in ['README.md','INSTRUCTIONS.html']:
        text=files[name].decode('utf-8');anchor='The key is deliberately excluded from the ZIP.'
        if text.count(anchor)!=1:raise ValueError('Customer instructions changed; review company packaging wording')
        if name == 'README.md':
            pattern=r'(## Licence key required\s*\n)[\s\S]*?(?=\n## |\Z)'
            body=f'\nKeep the included `LOA-Licence.key` beside `M365-LOA.exe`. {connection}\n'
        else:
            pattern=r'(<h2 id="licence-key-required">Licence key required</h2>)[\s\S]*?(?=</section>)'
            body=f'\n<p>Keep the included <code>LOA-Licence.key</code> beside <code>M365-LOA.exe</code>. {connection}</p>\n'
        text,count=re.subn(pattern,lambda m:m.group(1)+body,text)
        if count!=1:raise ValueError('Licence instructions section changed; review company packaging wording')
        text=text.replace('The existing `LICENSE` terms apply.','').replace('<p>The existing <code>LICENSE</code> terms apply.</p>','')
        # Apply the current auditor heading even when packaging an older verified base release.
        text=text.replace('M365 LOA Secure \u2014 colleague edition','M365 License Optimization Assessment')
        files[name]=text.encode('utf-8')
    validate_guides(files,release)
    # Retain build provenance in the private receipt, not the customer ZIP.
    del files['RELEASE.json']
    del files['LICENSE']
    files['SHA256SUMS.txt']=''.join(digest(data)+'  '+name+'\n' for name,data in sorted(files.items()) if name!='SHA256SUMS.txt').encode('utf-8')
    pending=out/'package.pending.zip'
    with zipfile.ZipFile(pending,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for name,data in sorted(files.items()):z.writestr(PREFIX+name,data)
    with zipfile.ZipFile(pending) as z:
        if len(z.infolist())!=7 or z.testzip() is not None or any(z.read(PREFIX+n)!=data for n,data in files.items()):raise ValueError('Company ZIP verification failed')
        # Verify the exact archived EXE/key, not a separate copy of the inputs.
        verification=out/'verification';verification.mkdir()
        for name in ['M365-LOA.exe','LOA-Licence.key']:(verification/name).write_bytes(z.read(PREFIX+name))
    slug=re.sub(r'[^A-Za-z0-9_-]+','-',unicodedata.normalize('NFKD',company).encode('ascii','ignore').decode()).strip('-')[:60] or 'Company'
    final=out/f'M365-LOA-Secure-{slug}-{release["version"]}-{licence_id[:8]}.zip'
    return {'pendingZip':str(pending),'zip':str(final),'zipSha256':digest(pending.read_bytes()),'sourceZip':str(Path(source).resolve()),'sourceZipSha256':source_hash,'company':company.strip(),'licenceId':licence_id,'files':7,'companyMetadata':metadata,'releaseMetadata':release,'verificationExe':str(verification/'M365-LOA.exe'),'verificationKey':str(verification/'LOA-Licence.key')}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['inspect','prepare']);parser.add_argument('--release-zip');parser.add_argument('--release-root');parser.add_argument('--request-file');args=parser.parse_args()
    root=Path(__file__).resolve().parent
    if args.action=='inspect':
        release_root=Path(args.release_root).absolute() if args.release_root else root.parent/'releases'
        no_links(release_root);published=release_root/'published';no_links(published)
        if args.release_zip:source=Path(args.release_zip).absolute()
        else:
            candidates=list(published.glob('*/M365-LOA-Secure.zip'))
            if not candidates:raise ValueError('No completed releases found')
            source=max(candidates,key=lambda p:p.parent.stat().st_mtime_ns)
        no_links(source);source=source.resolve()
        if not source.is_relative_to(published.resolve()):raise ValueError('Use a verified ZIP from the configured release root published directory')
        _,release,sha=read_base(source);print(json.dumps({'sourceZip':str(source),'sourceZipSha256':sha,'version':release['version']}))
    else:
        request=json.loads(Path(args.request_file).read_text(encoding='utf-8'))
        key_path=Path(request['keyFile']);no_links(key_path)
        if key_path.stat().st_size>128:raise ValueError('Key file too large')
        key=key_path.read_text(encoding='utf-8-sig').strip()
        print(json.dumps(prepare(request['sourceZip'],request['output'],request['company'],request['licenceId'],key,request['expiresAt'],reserved=request.get('reserved') is True)))
if __name__=='__main__':
    try:main()
    except Exception as error:print(str(error),file=sys.stderr);sys.exit(1)
