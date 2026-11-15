"""Local maintainer controller. Existing command-line tools own all mutations."""
from pathlib import Path
import contextlib, datetime as dt, hashlib, importlib.util, json, os, re, shutil, subprocess, sys, uuid

ROOT=Path(__file__).resolve().parents[1]
MUTATIONS={'Issue','SetExpiry','Revoke','Reactivate','Delete','package'}
HIDDEN={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}

def redact(text):
    text=re.sub(r'loa_[a-fA-F0-9]{64}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]+','[redacted]',str(text))
    text=re.sub(r'(?i)((?:authorization|oauth_token|refresh_token|api_token|client_secret)\s*[:=]\s*)[^\r\n]+',r'\1[redacted]',text)
    return text[:4000]

def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def no_links(path):
    p=Path(path).absolute()
    for item in (p,*p.parents):
        if item.is_symlink() or item.is_junction():raise ValueError('Linked workspace/output paths are not supported.')
    return p

def run_text(argv,cwd,timeout=120):
    with subprocess.Popen([str(a) for a in argv],cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace',**HIDDEN) as process:
        try:stdout,_=process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            # Read-only tools have a bounded wait. Stop descendants before releasing the operation lock.
            if os.name=='nt':subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True,timeout=30,**HIDDEN)
            else:process.kill()
            process.communicate()
            raise
        if process.returncode:raise RuntimeError(f'{Path(str(argv[0])).name} failed (exit {process.returncode}). Check authentication/prerequisites in Status and the maintainer guide.')
        if len(stdout)>8*1024*1024:raise ValueError('Command response exceeds the size limit.')
        return stdout

def run_json(argv,cwd,timeout=120):return json.loads(run_text(argv,cwd,timeout))
def git(source,*args):return run_text(['git','-C',str(source),*args],source).strip()
def version_at(source,commit):
    text=git(source,'show',commit+':CHANGELOG.md')
    found=re.search(r'Current:\s*\*\*v(\d+\.\d+\.\d+)\*\*',text)
    if not found:raise ValueError('No supported LOA version declaration at the selected revision.')
    return found[1]

def release_points(source,ref):
    rows=[]
    history=git(source,'log','--first-parent','-n','300','--format=%H%x09%cI%x09%s',ref,'--','CHANGELOG.md')
    for line in history.splitlines():
        commit,date,subject=line.split('\t',2)
        try:version=version_at(source,commit)
        except (ValueError,RuntimeError):continue
        try:previous=version_at(source,commit+'^')
        except (ValueError,RuntimeError):previous=None
        explicit=bool(re.match(r'Release\s+v'+re.escape(version)+r'(?:\D|$)',subject,re.I))
        if previous==version and not explicit:continue
        rows.append({'version':version,'commit':commit,'date':date[:10],'evidence':'Not verified'})
        if len(rows)>=30:break
    return rows

def evidence_status(runs,commit,branch):
    relevant=[r for r in runs if r.get('headSha')==commit and r.get('event')=='push' and r.get('headBranch')==branch]
    latest=[]
    for name in ['Pester Tests','PowerShell Static Analysis']:
        matches=[r for r in relevant if r.get('workflowName')==name]
        if not matches:return 'Not verified'
        latest.append(max(matches,key=lambda r:(r.get('createdAt',''),r.get('databaseId',0))))
    if any(r.get('status')!='completed' for r in latest):return 'Checks running'
    if any(r.get('conclusion')!='success' for r in latest):return 'Checks failed'
    if not all(r.get('executed') is True for r in latest):return 'Checks passed; test execution unverified'
    return 'GitHub checks passed'

def executed_tests(payload,workflow):
    required={'Pester Tests':{'Run Pester Tests'},'PowerShell Static Analysis':{'Analyze Git-visible PowerShell','Verify analyzer contract'}}.get(workflow,set())
    if not required:return False
    steps={s.get('name') for j in payload.get('jobs',[]) if j.get('conclusion')=='success' for s in j.get('steps',[]) if s.get('status')=='completed' and s.get('conclusion')=='success'}
    return required<=steps

def attach_execution_evidence(runs,commits,repo,source):
    from concurrent.futures import ThreadPoolExecutor
    latest={}
    for run in runs:
        if run.get('headSha') not in commits or run.get('workflowName') not in ('Pester Tests','PowerShell Static Analysis'):continue
        key=(run['headSha'],run['workflowName'])
        if key not in latest or (run.get('createdAt',''),run.get('databaseId',0))>(latest[key].get('createdAt',''),latest[key].get('databaseId',0)):latest[key]=run
    def inspect(run):
        run['executed']=False
        if run.get('conclusion')!='success' or not isinstance(run.get('databaseId'),int):return
        try:
            data=run_json(['gh','api',f"repos/{repo}/actions/runs/{run['databaseId']}/jobs?filter=latest&per_page=100"],source)
            run['executed']=executed_tests(data,run['workflowName'])
        except (OSError,RuntimeError,ValueError,subprocess.TimeoutExpired):pass
    with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(inspect,latest.values()))

def add_verified_sources(rows,workspace,source,ref):
    result=[dict(row) for row in rows];by_commit={row['commit']:row for row in result}
    package=load_package_module(workspace)
    for archive in no_links(Path(workspace)/'releases/published').glob('*/M365-LOA-Secure.zip'):
        try:
            _,meta,_=package.read_base(archive);tests=meta.get('verification',{}).get('source_tests',{})
            commit=meta.get('source_commit','');version=meta.get('version')
            if not re.fullmatch('[0-9a-f]{40}',commit) or tests.get('Failed')!=0 or tests.get('Passed',0)<=0 or tests.get('Passed',0)+tests.get('Skipped',0)!=tests.get('Total'):continue
            if version_at(source,commit)!=version:continue
            git(source,'merge-base','--is-ancestor',commit,ref)
            if commit not in by_commit:
                row={'commit':commit,'version':version,'date':meta.get('built_utc','')[:10],'evidence':'Not verified'}
                result.append(row);by_commit[commit]=row
            by_commit[commit]['evidence']='Source tests passed'
        except (ValueError,RuntimeError,OSError,KeyError,TypeError):continue
    return result

def revision_compatibility(source,commit,workspace=None):
    # Import from the installed tooling, not from the selected audit source.
    if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
    from source_compatibility import check_revision
    try:
        result=check_revision(Path(source),commit,Path(workspace) if workspace else ROOT)
        if not isinstance(result,dict) or result.get('source_commit')!=commit or type(result.get('compatible')) is not bool:
            raise ValueError('Compatibility receipt does not match the selected source revision.')
        return {**result,'reason':redact(result.get('reason',''))}
    except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as error:
        return {'compatible':False,'reason':'Secure compatibility could not be verified: '+redact(error),'contract':'','source_commit':commit}

def discover_versions(source,refresh=False,emit=lambda row:None,workspace=None):
    source=no_links(source)
    remote=git(source,'remote','get-url','origin')
    match=re.fullmatch(r'(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+?)(?:\.git)?',remote)
    if not match:raise ValueError('The source origin must identify a GitHub repository.')
    repo=match[1]
    warning=''
    if refresh:
        try:git(source,'fetch','origin')
        except (RuntimeError,subprocess.TimeoutExpired):warning='Could not fetch source updates; showing locally available release points.'
    try:ref=git(source,'symbolic-ref','refs/remotes/origin/HEAD');branch=ref.removeprefix('refs/remotes/origin/')
    except RuntimeError:
        metadata=run_json(['gh','repo','view',repo,'--json','defaultBranchRef'],source)
        branch=metadata['defaultBranchRef']['name'];ref='refs/remotes/origin/'+branch
    emit({'type':'progress','message':'Reading LOA release versions...'})
    rows=release_points(source,ref)
    try:
        runs=run_json(['gh','run','list','--repo',repo,'--branch',branch,'--event','push','--limit','1000','--json','headSha,headBranch,event,workflowName,status,conclusion,createdAt,databaseId,url'],source)
        emit({'type':'progress','message':'Verifying the actual GitHub test and analysis steps...'})
        attach_execution_evidence(runs,{row['commit'] for row in rows},repo,source)
        for row in rows:row['evidence']=evidence_status(runs,row['commit'],branch)
    except (RuntimeError,ValueError,subprocess.TimeoutExpired,OSError):
        warning=(warning+' GitHub test evidence is unavailable; use Status to check access.').strip()
    if workspace:rows=add_verified_sources(rows,workspace,source,ref)
    emit({'type':'progress','message':'Checking Secure packaging compatibility for each source revision...'})
    for row in rows:
        row['compatibility']=revision_compatibility(source,row['commit'],workspace)
        label='Secure compatible' if row['compatibility']['compatible'] else 'Secure incompatible'
        row['display']=f"v{row['version']} | {row['date']} | {row['evidence']} | {label} | {row['commit'][:8]}"
    return {'versions':rows,'warning':warning,'checkedAt':dt.datetime.now(dt.timezone.utc).isoformat(),'branch':branch}

def company_name(value):
    if not isinstance(value,str) or not value.strip() or len(value)>200 or any(ord(c)<32 or ord(c)==127 for c in value):raise ValueError('Enter a company name of 1-200 characters without control characters.')
    return value.strip()

def licence_id(value):
    if not isinstance(value,str) or str(uuid.UUID(value))!=value:raise ValueError('Select a valid key ID.')
    return value

def expiry_value(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',value):raise ValueError('Expiry must include a UTC date and time (YYYY-MM-DDTHH:MM:SSZ).')
    parsed=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
    if parsed<=dt.datetime.now(dt.timezone.utc):raise ValueError('Choose an expiry in the future.')
    return value

def command_for(workspace,action,request):
    if action not in MUTATIONS|{'list'}:raise ValueError('Unknown key action.')
    if action=='package':raise ValueError('Use the package workflow.')
    cmd=['pwsh','-NoProfile','-NonInteractive','-File',str(Path(workspace)/'licence-service/Manage-LoaLicence.ps1'),'-Action','List' if action=='list' else action]
    if action=='list':
        if request.get('includeDeleted'):cmd.append('-IncludeDeleted')
    elif action=='Issue':
        cmd+=['-Name',company_name(request.get('company'))]
        if request.get('expiry'):cmd+=['-ExpiresAt',expiry_value(request['expiry'])]
    else:
        cmd+=['-LicenceId',licence_id(request.get('id'))]
        if action=='SetExpiry':
            if request.get('noExpiry') and request.get('expiry'):raise ValueError('Choose either an expiry or no expiry.')
            cmd+=['-NoExpiry'] if request.get('noExpiry') else ['-ExpiresAt',expiry_value(request.get('expiry'))]
        if action=='Delete':cmd.append('-ConfirmDelete')
    return cmd

def key_rows(rows):
    if not isinstance(rows,list):raise ValueError('Unexpected key-list response.')
    result=[]
    for r in rows:
        identifier=licence_id(r.get('id'));expires=r.get('expires_at');expired=False
        if expires is not None:
            parsed=dt.datetime.fromtimestamp(expires,dt.timezone.utc) if isinstance(expires,(int,float)) else dt.datetime.fromisoformat(expires.replace('Z','+00:00'))
            expired=parsed<=dt.datetime.now(dt.timezone.utc);expires=parsed.isoformat().replace('+00:00','Z')
        result.append({'id':identifier,'company':redact(r.get('label','')),'status':r.get('status','unknown'),'expiry':expires or 'No expiry','expired':expired})
    return result

class ReleaseBuildError(RuntimeError):
    """The build stopped before the company-packaging command could mutate keys."""


def failure_result(action,error):
    before_package=action=='package' and isinstance(error,ReleaseBuildError)
    return {'type':'result','ok':False,'error':redact(str(error)) or 'Operation failed.','refreshKeys':action in MUTATIONS and not before_package}

def validate_package_result(workspace,row,base,company,key_id=None):
    target=no_links(row['zip']);boundary=Path(workspace).resolve()/'licence-service/private/company-packages'
    if not target.resolve().is_relative_to(boundary):raise ValueError('Unexpected company output location.')
    if row.get('company')!=company or (key_id and row.get('licenceId')!=key_id):raise ValueError('Company/key receipt mismatch.')
    if Path(row['sourceZip']).resolve()!=Path(base).resolve() or row.get('sourceZipSha256')!=digest(base):raise ValueError('Package used a different source release.')
    if row.get('files')!=7 or row.get('nativeLicenceCheck')!='passed' or row.get('zipSha256')!=digest(target):raise ValueError('Company package did not pass verification.')
    return {'zip':str(target),'company':company,'id':row['licenceId'],'message':'Company ZIP verified and ready.'}

def load_package_module(workspace):
    spec=importlib.util.spec_from_file_location('company_package',Path(workspace)/'licence-service/company_package.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def current_tool_hash(workspace):
    # Use exactly the same build inputs as prepare_build; do not infer compatibility from version alone.
    sys.path.insert(0,str(workspace))
    from release_support import tool_input_hash
    return tool_input_hash(Path(workspace))


def reusable_release(workspace,commit,version):
    root=no_links(Path(workspace)/'releases/published')
    package=load_package_module(workspace)
    try:expected=current_tool_hash(workspace)
    except (OSError,ValueError):return None
    candidates=sorted(root.glob('*/M365-LOA-Secure.zip'),key=lambda p:p.parent.name,reverse=True)
    for path in candidates:
        try:
            _,metadata,_=package.read_base(path)
            if metadata.get('source_commit')==commit and metadata.get('version')==version and metadata.get('tool_sha256')==expected:return path
        except (ValueError,OSError,KeyError,json.JSONDecodeError):continue
    return None

def run_build(workspace,source,commit,emit):
    root=Path(workspace)/'releases';runs=no_links(root/'runs');before={p.name for p in runs.glob('*')}
    argv=['pwsh','-NoProfile','-NonInteractive','-File',str(Path(workspace)/'New-SecureRelease.ps1'),'-SourceRepo',str(source),'-SourceRef',commit]
    # Build command already owns stage timeouts and cleanup. Its output contains paths/stages, never key material.
    with subprocess.Popen(argv,cwd=workspace,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',**HIDDEN) as process:
        for line in process.stdout:
            if line.startswith('[') or line.startswith('Release ready:'):emit({'type':'progress','message':redact(line.strip())})
        code=process.wait()
    receipts=[]
    for path in runs.glob('*/result.json'):
        if path.parent.name in before:continue
        row=json.loads(path.read_text(encoding='utf-8-sig'))
        if row.get('source_commit')==commit:receipts.append((path,row))
    if code or len(receipts)!=1 or receipts[0][1].get('status')!='complete':
        detail=' Inspect the new run under '+str(runs)+'.'
        if len(receipts)==1:
            path,row=receipts[0]
            reason=redact(row.get('error','')).strip()
            detail=(' '+reason if reason else '')+'\nSee build result: '+str(path)+'.'
        raise ReleaseBuildError('Secure release build failed; no company ZIP was created.'+detail)
    archive=no_links(receipts[0][1]['zip'])
    if not archive.resolve().is_relative_to((root/'published').resolve()) or digest(archive)!=receipts[0][1].get('zip_sha256'):raise ValueError('Built release receipt does not match output.')
    return archive

def create_package(workspace,source,request,emit):
    company=company_name(request.get('company'));commit=request.get('commit','')
    if not re.fullmatch('[0-9a-f]{40}',commit):raise ValueError('Select an exact LOA release revision.')
    version=version_at(source,commit)
    if version!=request.get('version'):raise ValueError('Selected version no longer matches its source revision.')
    compatibility=revision_compatibility(source,commit,workspace)
    if not compatibility['compatible']:
        raise ReleaseBuildError('This LOA version is not compatible with the current Secure builder. '+compatibility['reason'])
    # Check company/key eligibility before a long build. No implicit issuance in the default path.
    rows=run_json(command_for(workspace,'list',{}),workspace)
    key_id=request.get('id');new=bool(request.get('newKey'))
    if bool(key_id)==new:raise ValueError('Choose an existing key or explicitly create a new key.')
    if key_id:
        licence_id(key_id);matching=[r for r in key_rows(rows) if r['id']==key_id]
        if len(matching)!=1 or matching[0]['status']!='active' or matching[0]['expired'] or matching[0]['company'].casefold()!=company.casefold():raise ValueError('Select an active, unexpired key for this company.')
        keyfile=no_links(Path(workspace)/'licence-service/private'/(key_id+'.key'))
        if not keyfile.is_file():raise ValueError('Private key file missing. Restore it from your private backup.')
    elif any(str(r.get('label','')).casefold()==company.casefold() for r in rows):
        raise ValueError('This company already has a key. Select it, or use Issue in the Keys tab to deliberately create another.')
    if request.get('expiry'):expiry_value(request['expiry'])
    emit({'type':'progress','message':'Checking for a compatible verified Secure release...'})
    archive=reusable_release(workspace,commit,version)
    if archive:emit({'type':'progress','message':'Reusing the matching verified Secure release.'})
    else:archive=run_build(workspace,source,commit,emit)
    _,metadata,_=load_package_module(workspace).read_base(archive)
    if metadata.get('source_commit')!=commit or metadata.get('version')!=version:raise ValueError('Release revision mismatch.')
    cmd=['pwsh','-NoProfile','-NonInteractive','-File',str(Path(workspace)/'licence-service/New-CompanyPackage.ps1'),'-Company',company,'-ReleaseZip',str(archive)]
    if key_id:cmd+=['-LicenceId',key_id]
    elif request.get('expiry'):cmd+=['-ExpiresAt',request['expiry']]
    emit({'type':'progress','message':'Creating and validating the company ZIP online...'})
    return validate_package_result(workspace,run_json(cmd,workspace,timeout=None),archive,company,key_id)

def run_console_command(command,cwd):
    # Called inside a fresh console process. Explicit console handles prevent
    # login prompts/text from inheriting the parent's JSON protocol pipes.
    with open('CONIN$','r',encoding='utf-8') as input_stream, open('CONOUT$','w',encoding='utf-8') as output_stream:
        return subprocess.run(command,cwd=cwd,stdin=input_stream,stdout=output_stream,stderr=output_stream)

def status(workspace,source):
    rows=[{'item':name,'status':'Available' if shutil.which(name) else 'Missing'} for name in ['pwsh','git','python','node','dotnet','gh']]
    rows.extend([{'item':'LOA source','status':str(source)},{'item':'Secure workspace','status':str(workspace)}])
    try:run_text(['gh','auth','status'],workspace);gh='Connected'
    except (OSError,RuntimeError,subprocess.TimeoutExpired):gh='Sign in required / unavailable'
    rows.append({'item':'GitHub','status':gh})
    wrangler=Path(workspace)/'licence-service/node_modules/wrangler/bin/wrangler.js'
    try:
        run_json(['node',str(wrangler),'d1','execute','loa-licences','--remote','--command','SELECT 1 AS connection_ok;','--json'],Path(workspace)/'licence-service')
        cloud='Connected (database read verified)'
    except (OSError,RuntimeError,ValueError,subprocess.TimeoutExpired):cloud='Unavailable; see Cloudflare troubleshooting in the maintainer guide'
    rows.append({'item':'Cloudflare','status':cloud})
    return {'status':rows}

@contextlib.contextmanager
def operation_lock(folder):
    import msvcrt
    path=no_links(Path(folder)/'operation.lock')
    with path.open('a+b') as stream:
        stream.seek(0);stream.write(b'0');stream.flush();stream.seek(0)
        try:msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('Another Build Manager operation is running.')
        try:yield
        finally:stream.seek(0);msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)

def execute(workspace,source,request,emit):
    action=request.get('action')
    if action=='versions':return discover_versions(source,bool(request.get('refresh')),emit,workspace)
    if action=='status':return status(workspace,source)
    if action=='package':return create_package(workspace,source,request,emit)
    if action=='list':return {'keys':key_rows(run_json(command_for(workspace,action,request),workspace))}
    if action in MUTATIONS:
        # Mutations own per-stage timeouts/rollback. Keep the GUI lock until the entire command exits.
        run_json(command_for(workspace,action,request),workspace,timeout=None)
        # Confirm state through a fresh read; never use mutation output as proof of current status.
        return {'keys':key_rows(run_json(command_for(workspace,'list',{'includeDeleted':True}),workspace)),'message':'Key operation completed; list refreshed.'}
    raise ValueError('Unknown operation.')
