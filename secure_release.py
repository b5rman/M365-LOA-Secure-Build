"""Build an isolated, verified M365 LOA Secure release. Developed entirely by Bruno Vijverman."""
from pathlib import Path
import argparse, datetime, hashlib, json, os, re, shutil, subprocess, sys, time, uuid, zipfile
sys.modules.setdefault('secure_release', sys.modules[__name__])

class ReleaseError(RuntimeError): pass

PUBLIC_FILES = {'M365-LOA.exe','README.md','INSTRUCTIONS.html','LICENSE',
                'App registration/LOA-App-Registration-Setup.ps1','data/M365SkuPricing.csv',
                'RELEASE.json','SHA256SUMS.txt'}
FORBIDDEN = [Path('D:/M365-LOA-Secure'),Path('D:/M365-LOA-Colleagues')]

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write_json(path, value): Path(path).write_text(json.dumps(value,indent=2),encoding='utf-8')
def read_json(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))

# A positive signal distinguishes a qualified runtime from a broken host that exits zero.
POWERSHELL_PROBE = "if (-not $PSVersionTable.PSVersion.PreReleaseLabel -and $PSVersionTable.PSVersion -ge [version]'7.7') { exit 77 }; exit 1"

def select_build_powershell(installations):
    """Prefer the standard installation, then stable side-by-side installations."""
    candidates = [installations/'7', installations/'7.7']
    if installations.is_dir():
        candidates.extend(sorted(folder for folder in installations.iterdir()
                                 if folder.name not in ('7', '7.7') and re.fullmatch(r'[0-9]+(?:\.[0-9]+)*', folder.name)))
    deadline = time.monotonic() + 30
    for folder in candidates:
        executable = folder/'pwsh.exe'
        if not executable.is_file():
            continue
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            probe = subprocess.run([str(executable), '-NoProfile', '-NonInteractive', '-Command', POWERSHELL_PROBE],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=min(10, remaining), creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if probe.returncode == 77:
            return executable
    raise ReleaseError(f'Install stable PowerShell 7.7 or later under {installations}, then retry.')

def git(repo,*args):
    result=subprocess.run(['git','-C',str(repo),*args],capture_output=True,text=True,encoding='utf-8',timeout=180)
    if result.returncode: raise ReleaseError(result.stderr.strip() or 'Git command failed')
    return result.stdout.strip()

def resolve_commit(repo,ref):
    if not ref or ref.startswith('-'): raise ReleaseError('Provide a commit SHA or local tag/ref.')
    return git(repo,'rev-parse','--verify','--end-of-options',ref+'^{commit}')

def clone_source(repo,commit,dest):
    result=subprocess.run(['git','clone','--no-hardlinks','--no-checkout','--',str(repo),str(dest)],capture_output=True,text=True,timeout=180)
    if result.returncode: raise ReleaseError(result.stderr)
    # The Windows source suite includes CRLF byte-contract checks. Keep this
    # setting local to the clone; runtime overlay normalization happens later.
    git(dest,'config','core.autocrlf','true')
    git(dest,'checkout','--detach',commit)
    if git(dest,'rev-parse','HEAD')!=commit: raise ReleaseError('Checkout revision mismatch')

def validate_version(value):
    if not re.fullmatch(r'\d+\.\d+\.\d+',value or '') or any(int(n)>65534 for n in value.split('.')):
        raise ReleaseError('Version must have three numeric components from 0 to 65534.')
    return value

def reject_links(path):
    if not callable(getattr(Path,'is_junction',None)):
        raise ReleaseError('Python 3.12 or newer is required for Windows junction validation')
    p=Path(path).absolute()
    for part in [p,*p.parents]:
        if part.is_symlink() or part.is_junction():
            raise ReleaseError(f'Reparse/symlink path is not supported: {part}')

def validate_release_root(root,source,forbidden=FORBIDDEN):
    reject_links(root)
    for child in ['runs','published']: reject_links(Path(root)/child)
    resolved=Path(root).resolve()
    for boundary in [Path(source).resolve(),*(p.resolve() for p in forbidden)]:
        if resolved==boundary or resolved.is_relative_to(boundary) or boundary.is_relative_to(resolved):
            raise ReleaseError(f'Release root overlaps a protected directory: {boundary}')

def package_names(package):
    names=set()
    for p in package.rglob('*'):
        reject_links(p)
        if p.is_file(): names.add(p.relative_to(package).as_posix())
    return names

def write_checksums(package):
    names=package_names(package)
    if names != PUBLIC_FILES-{'SHA256SUMS.txt'}: raise ReleaseError('Unexpected public package files before hashing')
    (package/'SHA256SUMS.txt').write_text(''.join(sha(package/n)+'  '+n+'\n' for n in sorted(names)),encoding='utf-8')

def verify_package(package):
    if package_names(package)!=PUBLIC_FILES: raise ReleaseError('Package contains missing or unexpected files')
    rows=(package/'SHA256SUMS.txt').read_text().splitlines()
    expected={n:sha(package/n) for n in PUBLIC_FILES-{'SHA256SUMS.txt'}}
    actual={}
    for line in rows:
        digest,name=line.split('  ',1)
        if name in actual: raise ReleaseError('Duplicate checksum entry')
        actual[name]=digest
    if actual!=expected: raise ReleaseError('Package checksums do not match')

def publish_package(candidate,destination):
    reject_links(candidate); reject_links(destination)
    if destination.exists(): raise ReleaseError('Release destination already exists')
    package=candidate/'M365-LOA-Secure'; verify_package(package)
    archive=candidate/'M365-LOA-Secure.zip'
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for name in sorted(PUBLIC_FILES): z.write(package/name,'M365-LOA-Secure/'+name)
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None or len(z.namelist())!=len(PUBLIC_FILES) or set(z.namelist())!={'M365-LOA-Secure/'+n for n in PUBLIC_FILES}:
            raise ReleaseError('ZIP membership/integrity verification failed')
        for name in PUBLIC_FILES:
            if hashlib.sha256(z.read('M365-LOA-Secure/'+name)).hexdigest()!=sha(package/name): raise ReleaseError('ZIP content mismatch')
    write_json(candidate/'COMPLETE.json',{'zip_sha256':sha(archive),'files':len(PUBLIC_FILES)})
    reject_links(destination)
    candidate.rename(destination)
    verify_package(destination/'M365-LOA-Secure')
    if sha(destination/archive.name)!=read_json(destination/'COMPLETE.json')['zip_sha256']: raise ReleaseError('Published ZIP changed')
    return destination/archive.name

def run_step(name,command,cwd,logs,env=None,timeout=1800):
    log=logs/(name+'.log'); print(f'[{name}] started; log: {log}',flush=True)
    started=time.monotonic()
    with log.open('w',encoding='utf-8') as out:
        process=subprocess.Popen([str(a) for a in command],cwd=cwd,env=env,stdout=out,stderr=subprocess.STDOUT)
        try:
            while True:
                try: code=process.wait(timeout=30); break
                except subprocess.TimeoutExpired:
                    if time.monotonic()-started>timeout: raise ReleaseError(f'{name} exceeded {timeout}s')
                    print(f'[{name}] running ({int(time.monotonic()-started)}s)',flush=True)
        except BaseException:
            subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True)
            raise
    result={'step':name,'exit_code':code,'seconds':round(time.monotonic()-started,2),'log':str(log)}
    write_json(logs/(name+'.json'),result)
    if code: raise ReleaseError(f'{name} failed (exit {code}); see {log}')
    print(f'[{name}] passed ({result["seconds"]}s)',flush=True)
    return result

def run_release(args):
    from release_support import prepare_build, validate_suite, validate_native_release, source_suite_command, validate_node_dependencies
    tool=Path(__file__).resolve().parent
    repo=Path(args.source_repo).resolve(); commit=resolve_commit(repo,args.source_ref)
    root=Path(args.release_root or tool/'releases').absolute(); validate_release_root(root,repo)
    run_id=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+commit[:12]+'-'+uuid.uuid4().hex[:8]
    run=root/'runs'/run_id; reject_links(run); run.mkdir(parents=True)
    logs=run/'logs'; logs.mkdir(); checkout=run/'source'; build=run/'build'
    state={'run_id':run_id,'source_commit':commit,'status':'running','steps':[]}
    write_json(run/'result.json',state)
    try:
        from source_compatibility import check_revision
        compatibility=check_revision(repo,commit,tool)
        state['compatibility']=compatibility
        if not compatibility['compatible']:raise ReleaseError(compatibility['reason'])
        print('[compatibility] passed: '+compatibility['contract'],flush=True)
        program_files = os.environ.get('ProgramW6432') or os.environ['ProgramFiles']
        pwsh = str(select_build_powershell(Path(program_files)/'PowerShell'))
        env = os.environ.copy()
        env['PATH'] = str(Path(pwsh).parent) + os.pathsep + env.get('PATH', '')
        env['LOA_BUILD_PWSH'] = pwsh
        state['powershell'] = pwsh
        print(f'[PowerShell] Selected {pwsh}', flush=True)
        clone_source(repo,commit,checkout)
        declared=re.search(r'Current:\s*\*\*v(\d+\.\d+\.\d+)\*\*',(checkout/'CHANGELOG.md').read_text(encoding='utf-8-sig'))
        version=validate_version(args.version or (declared.group(1) if declared else ''))
        state['version']=version
        state['steps'].append(run_step('python-prerequisites',[sys.executable,'-c','import sys; sys.path.insert(0,sys.argv[1]); import cryptography, markdown_it, psutil; print("Python build dependencies: OK")',str(tool/'test-deps')],run,logs))
        command=source_suite_command(checkout,run/'source-tests',build,pwsh)
        # Prerequisites checked before long verification, using only selected-source pins.
        state['steps'].append(run_step('prerequisites',command['preflight'],run,logs,env))
        configuration=prepare_build(tool,checkout,build,version,commit,pwsh)
        state['steps'].append(run_step('source-node-dependencies',command['node_setup'],checkout,logs,env))
        state['source_node_dependencies']=validate_node_dependencies(checkout,command['node_dependencies'])
        state['steps'].append(run_step('source-tests',command['suite'],checkout,logs,env))
        source_result=validate_suite(run/'source-tests/suite-result.json',len(list((checkout/'tests').rglob('*.Tests.ps1'))),checkout)
        if source_result.get('Receipt',{}).get('Commit')!=commit or git(checkout,'diff','HEAD','--'):
            raise ReleaseError('Source suite changed its selected source revision or tracked inputs')
        env['LOA_BUILD_CACHE_ROOT']=str(tool); env['PYTHONPATH']=str(tool/'test-deps')+os.pathsep+env.get('PYTHONPATH','')
        commands=[
            ('release-build',[pwsh,'-NoProfile','-File','build.ps1']),
            ('fixture-build',[pwsh,'-NoProfile','-File','build.ps1','-Fixture']),
            ('launcher-tests',[sys.executable,'-m','unittest','test_launcher','-v']),
            ('prepare-checks',[sys.executable,'prepare-verification.py']),
            ('memory-tests',[pwsh,'-NoProfile','-File','verify-memory-scenarios.ps1']),
            ('file-reports',[sys.executable,'measure-report-run.py','--baseline']),
            ('report-build',[pwsh,'-NoProfile','-File','build.ps1','-ReportFixture']),
            ('native-reports',[sys.executable,'measure-report-run.py']),
            ('report-parity',[pwsh,'-NoProfile','-File','compare-report-results.ps1']),
            ('release-check',[str(build/'release-publish/M365-LOA.exe'),'--check']),
            ('render-guide',[sys.executable,'render-instructions.py']),
            ('licence-gate',[sys.executable,'verify-licence-gate.py'])]
        for name,cmd in commands:
            state['steps'].append(run_step(name,cmd,build,logs,env))
            write_json(run/'result.json',state)
        verification=validate_native_release(build,version,pwsh)
        provenance={'product':'M365-LOA Secure','version':version,'source_commit':commit,'built_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    'tool_sha256':configuration['tool_sha256'],'scenario_count':configuration['scenario_count'],
                    'runtime_contract':configuration['runtime_contract'],
                    'licensing':configuration['licensing'],
                    'verification':{'source_tests':{k:source_result[k] for k in ['Passed','Failed','Skipped','Total']},**verification}}
        if 'capabilities' in configuration:
            if read_json(build/'source-runtime-contract.json')['capabilities']!=configuration['capabilities']:
                raise ReleaseError('Review capability changed after export')
            provenance['capabilities']=configuration['capabilities']
            provenance['review_menu_version']=configuration['review_menu_version']
        candidate=run/'candidate'; public=candidate/'M365-LOA-Secure'; public.mkdir(parents=True)
        sources={'M365-LOA.exe':build/'release-publish/M365-LOA.exe','README.md':build/'COLLEAGUE-README.md','INSTRUCTIONS.html':build/'INSTRUCTIONS.html',
                 'LICENSE':checkout/'LICENSE','App registration/LOA-App-Registration-Setup.ps1':checkout/'App registration/LOA-App-Registration-Setup.ps1',
                 'data/M365SkuPricing.csv':checkout/'data/M365SkuPricing.csv'}
        for name,source in sources.items():
            reject_links(source); target=public/name; target.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(source,target)
        write_json(public/'RELEASE.json',provenance); write_checksums(public)
        destination=root/'published'/f'M365-LOA-Secure-{version}-{run_id}'
        reject_links(destination)
        destination.parent.mkdir(exist_ok=True)
        archive=publish_package(candidate,destination)
        state.update(status='complete',zip=str(archive),release_folder=str(destination),zip_sha256=sha(archive))
        write_json(run/'result.json',state)
        print(f'Release ready: {archive}\nEvidence: {run}',flush=True)
    except BaseException as ex:
        state.update(status='failed',error=str(ex)); write_json(run/'result.json',state); raise

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref',required=True); parser.add_argument('--source-repo',default='D:/M365-LOA-v2')
    parser.add_argument('--version'); parser.add_argument('--release-root')
    try: run_release(parser.parse_args())
    except (ReleaseError,OSError,ValueError,subprocess.SubprocessError) as ex:
        print(f'Release stopped: {ex}',file=sys.stderr); return 1
    return 0
if __name__=='__main__': sys.exit(main())
