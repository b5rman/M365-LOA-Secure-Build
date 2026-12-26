"""Read-only compatibility checks against immutable LOA Git revisions."""
from pathlib import Path, PurePosixPath
import io, json, os, re, subprocess

MANIFEST='packaging/loa-runtime-contract.json'
EXPORTER='tools/Export-LoaRuntime.ps1'
DATA={'data/LOA_RulePack_M365.json','data/M365SkuData.json','data/M365SkuPricing.csv','remediation/RemediationActions.json'}
ENTRIES={'audit':'Invoke-M365LOA.ps1','auditLogProbe':'tools/Invoke-AuditLogProbe.ps1'}
REPORTS={'postprocess/M365-Heatmap.ps1','postprocess/M365-SummaryXLS.ps1','postprocess/M365-RemediationPlan.ps1'}
MEMORY_TESTS={'tests/Classes.Tests.ps1','tests/Scenarios.Tests.ps1','tests/ScenarioEngine.Tests.ps1'}
PINS={'Pester','Microsoft.Graph.Authentication','Microsoft.Graph.Identity.DirectoryManagement','ImportExcel'}


def parse_json(text):
    def unique(pairs):
        row={}
        for key,value in pairs:
            if key in row:raise ValueError('Duplicate contract key: '+key)
            row[key]=value
        return row
    return json.loads(text,object_pairs_hook=unique)


def safe_path(value):
    if not isinstance(value,str) or not value or len(value)>240 or any(ord(c)<32 for c in value):raise ValueError('Invalid runtime path')
    parts=value.split('/')
    if any(not p or p in ('.','..') or p[-1] in ' .' or re.search(r'[<>:"\\|?*]',p) or re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?',p) for p in parts):raise ValueError('Unsafe runtime path: '+value)
    return value


REVIEW_MODULES = {f'modules/{name}.psm1' for name in (
    'AssessmentText', 'AuditLogCollection', 'CaConsultantDiagnostics', 'Classes',
    'ComplianceCollection', 'Connection', 'ConsultantReview', 'ConsultantReviewWorkbook',
    'DocxFinalize', 'EntraCollection', 'ExcelWriter', 'ExoCollection',
    'GraphCollection', 'Helpers', 'OutputWriter', 'PbiActivityCollection',
    'PstnCollection', 'RemediationEngine', 'RemediationText', 'ReportReproduce',
    'ReportSnapshot', 'ScenarioEngine', 'SecureReports', 'SignInLogCollection',
    'SkuInventory', 'SummaryEngine', 'TagDisplay', 'TargetLicense',
    'UserContext',
)}
REVIEW_CAPABILITY = {'version': 1, 'privateSchema': 1, 'module': 'modules/ConsultantReview.psm1'}


def validate_manifest(doc,available,modes=None):
    if not isinstance(doc,dict) or type(doc.get('schemaVersion')) is not int or doc['schemaVersion'] not in (1, 2):
        raise ValueError('Unsupported LOA runtime schemaVersion; update Secure tooling')
    version = doc['schemaVersion']
    review = None
    if version == 1 and any(key.casefold() == 'capabilities' for key in doc):
        raise ValueError('Runtime v1 cannot advertise review capabilities')
    if version == 2:
        caps = doc.get('capabilities')
        if caps != {'consultantReview': REVIEW_CAPABILITY} or any(
                type(caps['consultantReview'][key]) is not int for key in ('version', 'privateSchema')):
            raise ValueError('Unsupported review capability')
        review = caps['consultantReview'].copy()
    if type(doc.get('memorySourceVersion')) is not int or doc['memorySourceVersion']!=1:raise ValueError('Unsupported LOA memorySourceVersion; update Secure tooling')
    if doc.get('entryPoints')!=ENTRIES or doc.get('classSource')!='modules/Classes.psm1' or doc.get('moduleDirectory')!='modules' or doc.get('scenarioDirectory')!='scenarios':raise ValueError('Unsupported runtime entry/module contract')
    for field,expected in [('profiles',{'Standard','Secure'}),('reportScripts',REPORTS),('dataFiles',DATA),('memoryTestFiles',MEMORY_TESTS)]:
        values=doc.get(field)
        if not isinstance(values,list) or any(not isinstance(v,str) for v in values) or len(values)!=len(expected) or set(values)!=expected:raise ValueError('Unsupported runtime '+field)
    pins=doc.get('testModules')
    if not isinstance(pins,dict) or set(pins)!=PINS or any(not isinstance(v,str) or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',v) for v in pins.values()):raise ValueError('Unsupported source test-module pins')
    node=doc.get('nodeTestDependencies')
    if not isinstance(node,dict) or set(node)!={'docx'} or not isinstance(node['docx'],str) or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',node['docx']):raise ValueError('Unsupported source Node test dependencies')
    names=set(ENTRIES.values())|REPORTS|DATA
    for field,directory,extension in [('moduleFiles','modules','.psm1'),('scenarioFiles','scenarios','.ps1')]:
        values=doc.get(field)
        if not isinstance(values,list) or not values or any(not isinstance(n,str) for n in values) or len(set(values))!=len(values):raise ValueError('Invalid runtime inventory: '+field)
        for name in values:
            safe_path(name)
            p=PurePosixPath(name)
            if len(p.parts)!=2 or p.parts[0]!=directory or p.suffix!=extension:raise ValueError('Invalid runtime inventory path: '+name)
        names.update(values)
    if 'modules/Classes.psm1' not in names:raise ValueError('Missing declared runtime class source')
    if version == 2 and set(doc['moduleFiles']) != REVIEW_MODULES:
        raise ValueError('Unsupported review module inventory')
    required=names|MEMORY_TESTS|{MANIFEST,EXPORTER,'tools/Invoke-LoaSuite.ps1'}
    # Inspect case aliases BEFORE selecting exact-case logical paths. A Windows
    # checkout cannot represent two Git entries that differ only by directory case.
    folded={}
    relevant={n.casefold() for n in required}
    for name in available:
        key=name.casefold()
        if key in folded and (key in relevant or key.split('/')[0] in ('modules','scenarios','data','remediation')):
            raise ValueError('Runtime path case collision: '+name)
        folded[key]=name
    for name in available:
        directory=name.split('/')[0]
        if directory.casefold() in ('modules','scenarios','data','remediation'):
            safe_path(name)
            if directory!=directory.casefold():raise ValueError('Unsupported runtime directory casing: '+name)
            if name not in names:raise ValueError('Undeclared runtime file: '+name)
    seen=set()
    for name in sorted(required):
        safe_path(name)
        if name.casefold() in seen:raise ValueError('Runtime path case collision: '+name)
        seen.add(name.casefold())
        if name not in available:raise ValueError('Missing required runtime input: '+name)
        if modes is not None and modes.get(name) not in ('100644','100755'):raise ValueError('Runtime input is not a regular Git file: '+name)
    count=sum(n.startswith('scenarios/') for n in names)
    if count<1:raise ValueError('Runtime contract contains no scenarios')
    return {'contract':f'loa-runtime-v{version}','review_capability':review,'manifest':doc,'files':sorted(names),'scenario_count':count}


def no_links(path):
    for item in (path,*path.parents):
        if item.is_symlink() or item.is_junction():raise ValueError('Linked runtime input is unsupported: '+str(item))


def snapshot_contract(source):
    source=Path(source).absolute();no_links(source)
    manifest=source/MANIFEST;no_links(manifest)
    doc=parse_json(manifest.read_text(encoding='utf-8-sig'))
    available=set()
    # Only inspect declared resource areas; private or developer folders elsewhere
    # neither enter the payload nor affect compatibility.
    fixed=set(ENTRIES.values())|REPORTS|DATA|MEMORY_TESTS|{MANIFEST,EXPORTER,'tools/Invoke-LoaSuite.ps1'}
    for name in fixed:
        p=source/name;no_links(p)
        if p.is_file():available.add(name)
    for directory in ('modules','scenarios','data','remediation'):
        folder=source/directory;no_links(folder)
        if not folder.is_dir():continue
        for base,dirs,files in os.walk(folder,followlinks=False):
            for name in dirs+files:no_links(Path(base)/name)
            available.update((Path(base)/name).relative_to(source).as_posix() for name in files)
    return validate_manifest(doc,available)


MAX_BLOB_BYTES = 16 * 1024 * 1024
MAX_BATCH_BYTES = 64 * 1024 * 1024


def git_bytes(source,*args,requests=None,max_bytes=16*1024*1024):
    env=os.environ.copy()
    for key in ('GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_COMMON_DIR'):env.pop(key,None)
    result=subprocess.run(['git','--no-replace-objects','-C',str(source),*args],input=requests,capture_output=True,timeout=60,env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    if result.returncode:raise ValueError('Could not read selected source revision from Git')
    if len(result.stdout)>max_bytes:raise ValueError('Git output exceeds supported size')
    return result.stdout


def legacy_contract(tool,commit):
    doc=parse_json((Path(tool)/'release-assets/legacy-contracts.json').read_text(encoding='utf-8-sig'))
    if doc.get('schemaVersion')!=1:raise ValueError('Unsupported legacy compatibility registry')
    row=doc.get('commits',{}).get(commit)
    if row is None:raise ValueError('This LOA revision has no supported runtime packaging contract. Use a contract-bearing LOA release or an explicitly supported legacy release.')
    return 'legacy-'+row['version']


def check_revision(source,commit,tool):
    if not isinstance(commit,str) or not re.fullmatch('[0-9a-f]{40}',commit):raise ValueError('Compatibility requires an exact source commit SHA')
    result={'compatible':False,'reason':'','contract':'','source_commit':commit}
    try:
        if git_bytes(source,'cat-file','-t',commit).strip()!=b'commit':raise ValueError('Selected source ID is not a Git commit')
        modes={}
        for entry in git_bytes(source,'ls-tree','-r','-z',commit).split(b'\0'):
            if not entry:continue
            header,name=entry.split(b'\t',1)
            mode,kind,oid=header.decode('ascii').split(' ')
            modes[name.decode('utf-8')]=mode if kind=='blob' else kind
        if MANIFEST in modes:
            if modes[MANIFEST] not in ('100644','100755'):raise ValueError('Runtime contract is not a regular Git file')
            doc=parse_json(git_bytes(source,'show',commit+':'+MANIFEST).decode('utf-8-sig'))
            checked=validate_manifest(doc,set(modes),modes)
            result['contract']=checked['contract']
        else:
            # Exact commit IDs bind every historical source byte. Never try a
            # drifting legacy text adapter merely because a contract is absent.
            result['contract']=legacy_contract(tool,commit)
        result.update(compatible=True,reason='Source packaging contract supported; the release command still runs full source and native verification.')
    except (ValueError,OSError,subprocess.SubprocessError) as error:
        result['reason']=str(error)
    return result


def check_review_checkout(source, commit, contract):
    """Validate the test checkout before reading the selected revision's raw blobs."""
    source = Path(source)
    selected = check_revision(source, commit, Path(__file__).parent)
    if not selected['compatible'] or selected['contract'] != 'loa-runtime-v2':
        raise ValueError('Selected revision lacks a supported review contract')
    manifest = parse_json(git_bytes(source, 'show', commit + ':' + MANIFEST).decode('utf-8-sig'))
    if manifest != contract['manifest'] or contract != snapshot_contract(source):
        raise ValueError('Selected review contract changed')
    names = [*contract['files'], MANIFEST, EXPORTER]
    if git_bytes(source, 'diff', '--no-ext-diff', '--name-only', commit, '--', *names):
        raise ValueError('Runtime checkout differs from selected revision')
    return names


def revision_blobs(source, commit, names):
    # Check sizes before capturing content. Fetch only the immutable object IDs
    # we measured, and count duplicate objects once per requested path.
    names = tuple(names)
    requests = ''.join(f'{commit}:{safe_path(name)}\n' for name in names).encode('utf-8')
    metadata = io.BytesIO(git_bytes(source, 'cat-file', '--batch-check', requests=requests))
    objects = []
    total = 0
    for name in names:
        row = re.fullmatch(rb'([0-9a-f]{40}) blob ([0-9]+)\n', metadata.readline())
        if not row:
            raise ValueError('Invalid runtime blob metadata: ' + name)
        size = int(row[2])
        if size > MAX_BLOB_BYTES:
            raise ValueError(f'Runtime file exceeds {MAX_BLOB_BYTES} bytes: {name}')
        total += size
        if total > MAX_BATCH_BYTES:
            raise ValueError(f'Runtime aggregate exceeds {MAX_BATCH_BYTES} bytes at {name}')
        objects.append((row[1], size))
    if metadata.read(1):
        raise ValueError('Unexpected runtime blob metadata')

    requests = b''.join(oid + b'\n' for oid, _ in objects)
    # Each record adds the ASCII header "blob <size>\n" and one trailing LF.
    framed_size = total + sum(7 + len(str(size)) for _, size in objects)
    data = io.BytesIO(git_bytes(source, 'cat-file', '--batch=%(objecttype) %(objectsize)',
                                requests=requests, max_bytes=framed_size))
    for name, (_, size) in zip(names, objects):
        if data.readline() != b'blob %d\n' % size:
            raise ValueError('Unexpected runtime blob header: ' + name)
        blob = data.read(size)
        if len(blob) != size or data.read(1) != b'\n':
            raise ValueError('Incomplete runtime blob: ' + name)
        yield name, blob
    if data.read(1):
        raise ValueError('Unexpected Git batch output')


def stage_review_inputs(source, commit, destination, contract):
    # The source suite needs CRLF. Give the Disk exporter a separate, unfiltered tree.
    names = check_review_checkout(source, commit, contract)
    for name, blob in revision_blobs(source, commit, names):
        target = destination/name
        no_links(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            stream.write(blob)


def verify_revision_export(source, commit, snapshot, contract):
    """Check every exported file against its Git blob, independent of checkout filters."""
    snapshot = Path(snapshot)
    check_review_checkout(source, commit, contract)
    copies = {name: snapshot/name for name in contract['files']}
    copies[MANIFEST] = snapshot.parent/'source-runtime-contract.json'
    copies[EXPORTER] = snapshot.parent/'export-runtime.ps1'
    for name, blob in revision_blobs(source, commit, copies):
        target = copies[name]
        no_links(target)
        if target.read_bytes() != blob:
            raise ValueError('Runtime copy differs from selected revision: ' + name)
