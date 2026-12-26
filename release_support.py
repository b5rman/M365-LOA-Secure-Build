"""Source adaptation and verification contracts. Developed entirely by Bruno Vijverman."""
from pathlib import Path
import ast, hashlib, io, json, os, re, shutil, struct, subprocess, sys, tempfile, xml.etree.ElementTree as ET, zipfile
from secure_release import ReleaseError, git, read_json, write_json, sha, reject_links
from release_licence import apply_licence_contract, INPUTS as LICENCE_INPUTS
from source_compatibility import MANIFEST, EXPORTER, snapshot_contract, legacy_contract
from runtime_export import export_runtime

DATA = {'data/LOA_RulePack_M365.json','data/M365SkuData.json','data/M365SkuPricing.csv','remediation/RemediationActions.json'}
FIXED = {'Invoke-M365LOA.ps1','tools/Invoke-AuditLogProbe.ps1','postprocess/M365-Heatmap.ps1','postprocess/M365-SummaryXLS.ps1','postprocess/M365-RemediationPlan.ps1'} | DATA
TOOLING = ['launcher/Program.cs','launcher/Launcher.csproj','bootstrap.ps1','memory-loader.ps1','build.ps1','pack.py',
 'prepare-memory.py','runtime_export.py','source_compatibility.py','prepare-verification.py','test-memory-load.ps1','verify-memory-scenarios.ps1','verify-reports.ps1',
 'test_launcher.py','console-session-helper.py','cancel-check/TestCancellation.cs','cancel-check/TestCancellation.csproj',
 'measure-report-run.py','render-instructions.py','instructions-template.html','instructions-fonts.css','COLLEAGUE-README.md','verify-licence-gate.py']

def tool_input_hash(tool):
    names=TOOLING+['secure_release.py','release_support.py','release-assets/legacy-contracts.json',
        'release-assets/secure-source.patch','release-assets/source-layout.json','release-assets/launcher-unicode-test.py',
        'release-assets/compare-report-results.ps1']+LICENCE_INPUTS
    for name in names:reject_links(Path(tool)/name)
    return hashlib.sha256(''.join(sha(Path(tool)/n) for n in names).encode()).hexdigest()

def replace(path,old,new,count=1):
    content=path.read_text(encoding='utf-8-sig')
    if content.count(old)!=count: raise ReleaseError(f'Build-tool adaptation changed in {path.name}: {old[:70]}')
    path.write_text(content.replace(old,new),encoding='utf-8',newline='\n')

def apply_unicode_contract(build,tool,include_test=True):
    replace(build/'bootstrap.ps1',"$ErrorActionPreference='Stop'", "$ErrorActionPreference='Stop'\nif ([Console]::IsOutputRedirected -or [Console]::IsErrorRedirected) { [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false) }")
    replace(build/'launcher/Program.cs','        // Capture ownership before PowerShell joins the console.',
            '        // Redirected output must not depend on the Windows console code page.\n        if (Console.IsOutputRedirected || Console.IsErrorRedirected)\n            Console.OutputEncoding = new UTF8Encoding(false);\n        // Capture ownership before PowerShell joins the console.')
    if include_test:
        marker='    def test_help_and_version_without_extracting(self):'
        replace(build/'test_launcher.py',marker,(tool/'release-assets/launcher-unicode-test.py').read_text(encoding='utf-8')+'\n'+marker)

def source_suite_command(source,output,build,pwsh='pwsh'):
    if (source/MANIFEST).is_file():
        manifest=snapshot_contract(source)['manifest']
        pins=manifest['testModules'];node_dependencies=manifest['nodeTestDependencies']
    else:
        revision=git(source,'rev-parse','HEAD')
        legacy_contract(Path(__file__).parent,revision)
        node_dependencies=read_json(Path(__file__).parent/'release-assets/legacy-contracts.json')['commits'][revision]['nodeTestDependencies']
        workflow=(source/'.github/workflows/pester.yml').read_text(encoding='utf-8-sig')
        match=re.search(r'\$pins\s*=\s*\[ordered\]@\{(.*?)\n\s*\}',workflow,re.S)
        if not match: raise ReleaseError('Selected source CI module pin contract is unsupported')
        pins=dict(re.findall(r"'([A-Za-z0-9.]+)'\s*=\s*'(\d+\.\d+\.\d+)'",match.group(1)))
        if set(pins)!={'Pester','Microsoft.Graph.Authentication','Microsoft.Graph.Identity.DirectoryManagement','ImportExcel'}:
            raise ReleaseError('Selected source requires a module-pin contract update')
    checks=["$ErrorActionPreference='Stop'", "foreach($tool in @('git','dotnet','node','python')){Get-Command $tool -ErrorAction Stop | Out-Null}"]
    checks += [f"Import-Module '{name}' -RequiredVersion '{version}' -ErrorAction Stop -DisableNameChecking" for name,version in pins.items()]
    checks += [f"if(@(Get-Module -ListAvailable ImportExcel | Where-Object Version -gt ([version]'{pins['ImportExcel']}')).Count){{throw 'A newer ImportExcel would override the selected CI pin'}}", "Write-Host 'Selected-source test prerequisites: OK'"]
    checks += ["if(-not @(& dotnet --list-sdks | Where-Object {$_ -match '^10\\.'}).Count){throw '.NET 10 SDK is required'}"]
    script=output.parent/'prerequisites.ps1'; script.write_text('\n'.join(checks),encoding='utf-8')
    runner=output.parent/'run-source-tests.ps1'
    # Each shard starts a fresh pwsh. Set its native stdout decoder before Pester
    # captures UTF-8 output from Node, including when the GUI has no console.
    worker=output.parent/'run-source-worker.ps1'
    worker.write_text("""param([Parameter(Mandatory)][string]$JobPath)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
& $env:LOA_SOURCE_WORKER -JobPath $JobPath
exit $LASTEXITCODE
""",encoding='utf-8')
    literals=','.join("'"+n+'='+v+"'" for n,v in pins.items() if n!='Pester')
    # Parameters carry paths as data; generated code contains only validated module names/versions.
    runner.write_text("param($Source,$Output)\n$ErrorActionPreference='Stop'\n"+
        "$env:LOA_SOURCE_WORKER = Join-Path $Source 'tools/LoaSuite.Worker.ps1'\n"+
        f"& (Join-Path $Source 'tools/Invoke-LoaSuite.ps1') -WorkerPath (Join-Path $PSScriptRoot 'run-source-worker.ps1') -Shards 3 -PesterVersion '{pins['Pester']}' -PinnedModule @({literals}) -OutputDirectory $Output\nexit $LASTEXITCODE\n",encoding='utf-8')
    node_setup=output.parent/'install-source-node-deps.ps1'
    node_setup.write_text("param([string]$Source,[ValidatePattern('^[0-9]+\\.[0-9]+\\.[0-9]+$')][string]$DocxVersion)\n$ErrorActionPreference='Stop'\n& npm install --prefix $Source --no-save --package-lock=false --ignore-scripts --no-audit --no-fund ('docx@'+$DocxVersion)\nif($LASTEXITCODE -ne 0){throw 'Source Node dependency installation failed'}\n",encoding='utf-8')
    return {'preflight':[pwsh,'-NoProfile','-File',str(script)],
            'node_setup':[pwsh,'-NoProfile','-File',str(node_setup),str(source),node_dependencies['docx']],
            'node_dependencies':node_dependencies,
            'suite':[pwsh,'-NoProfile','-File',str(runner),str(source),str(output)]}


def validate_node_dependencies(source,expected):
    for name,version in expected.items():
        package=source/'node_modules'/name/'package.json';reject_links(package)
        if read_json(package).get('version')!=version:raise ReleaseError('Source Node dependency version mismatch: '+name)
    probe=subprocess.run(['node','-e',"require(require.resolve('docx',{paths:[process.argv[1]]}));",str(source)],cwd=source,capture_output=True,text=True,timeout=60)
    if probe.returncode:raise ReleaseError('Source Node dependency could not be loaded; see isolated dependency setup')
    return expected


def validate_suite(path,expected_files,source=None):
    result=read_json(path)
    if result.get('Verdict')!='PASS' or any(result.get(k)!=0 for k in ['Failed','NotRun','Inconclusive']) or result.get('Total',0)<=0:
        raise ReleaseError('Source test suite did not complete cleanly')
    if result.get('Files')!=expected_files or result.get('Containers')!=expected_files or result.get('Failures'):
        raise ReleaseError('Source test suite did not cover every planned file')
    if result.get('Passed',0)+result.get('Skipped',0)!=result['Total']: raise ReleaseError('Source test totals inconsistent')
    if not isinstance(result.get('Shards'),int) or result['Shards']<1: raise ReleaseError('Missing source-test shard receipt')
    if 'Shards' in result:
        shards=result.get('ShardResults',[])
        if len(shards)!=result['Shards'] or any(s.get('ExitCode')!=0 or s.get('TimedOut') or not s.get('HasResult') for s in shards):
            raise ReleaseError('Missing or failed source test shard')
    # Preserve exact skipped names/reasons for this run; allow only reviewed optional Word/JS tests and price-guard cases.
    skipped=[]
    for xml in Path(path).parent.glob('shard-*.xml'):
        for node in ET.parse(xml).iter('test-case'):
            if node.get('result') in ('Skipped','Ignored','Inconclusive') or node.get('executed')=='False':
                text=' '.join(node.itertext()); name=node.get('fullname') or node.get('name','')
                # The local demo utility is gitignored and absent in a clean release clone.
                demo_unavailable=(name=='Reviewed account in the emitted heatmap.omits reviewed free text from the static demo utility output'
                                  and source is not None and source.is_dir() and not (source/'anonymize_heatmap.py').exists())
                optional=(demo_unavailable or name.startswith(('docx brand --','tests/js -- the Node test suite for the two docx generators.'))
                          or (name.startswith('M365-AssessmentDoc.ps1 --') and 'Word page' in name)
                          or name=='Complete-LoaWordDocument -- the Word refresh (LOA_TEST_WORD=1 only).fills the Table of Contents, clears the update-fields flag and the dirty marker, and stamps Word as the application'
                          or name=='Invoke-LoaScriptAnalysis contract.rejects an explicit symbolic-link file when the host grants link privilege'
                          or 'the variant has no price row, so the price guard owns this case' in text)
                if not optional:
                    raise ReleaseError(f'Unreviewed skipped test: {name}')
                skipped.append({'name':name,'reason':text.strip()})
    if result.get('Skipped',0) and len(skipped)!=result['Skipped']: raise ReleaseError('Skipped test evidence is incomplete')
    if skipped: write_json(Path(path).parent/'reviewed-skips.json',skipped)
    return result

def runtime_files(source):
    if (source/MANIFEST).is_file():
        try:return set(snapshot_contract(source)['files'])
        except ValueError as error:raise ReleaseError(str(error)) from error
    names=set(FIXED)
    # The reviewed upstream layout includes deliberately omitted developer/Word
    # utilities. New helpers/assets outside the extensible directories require
    # a maintainer to declare whether the native runtime needs them.
    layout=read_json(Path(__file__).parent/'release-assets/source-layout.json')
    reviewed=set(layout['reviewed_paths'])
    extensible={'modules','scenarios','tests','docs','.github','.git'}
    unknown=sorted(p.relative_to(source).as_posix() for p in source.rglob('*')
                   if p.is_file() and p.relative_to(source).parts[0] not in extensible
                   and p.relative_to(source).as_posix() not in reviewed)
    if unknown: raise ReleaseError('Unsupported source dependency layout; review new files: '+', '.join(unknown))
    actual_data={p.relative_to(source).as_posix() for folder in ['data','remediation'] for p in (source/folder).rglob('*') if p.is_file()}
    if actual_data!=DATA: raise ReleaseError('Runtime data files changed; review the native extraction allowlist before releasing')
    for directory,extension in [('modules','.psm1'),('scenarios','.ps1')]:
        files=list((source/directory).rglob('*'))
        if any(p.is_file() and (p.parent!=source/directory or p.suffix!=extension) for p in files):
            raise ReleaseError(f'Unsupported runtime dependency in {directory}')
        names.update(p.relative_to(source).as_posix() for p in files if p.is_file())
    for name in names:
        p=source/name; reject_links(p)
        if not p.is_file(): raise ReleaseError(f'Missing required runtime input: {name}')
    return names

def apply_runtime_patch(snapshot,patch):
    # git apply must treat this private snapshot as its root, even inside the
    # version-controlled tooling checkout. Otherwise Git can silently skip paths.
    env=os.environ.copy()
    for name in ['GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_COMMON_DIR']:
        env.pop(name,None)
    env['GIT_CEILING_DIRECTORIES']=str(Path(snapshot).resolve().parent)
    for check in [True,False]:
        args=['git','apply']+(['--check'] if check else [])+['--whitespace=nowarn',str(Path(patch).resolve())]
        result=subprocess.run(args,cwd=snapshot,env=env,capture_output=True,text=True,encoding='utf-8',timeout=180)
        if result.returncode:raise ReleaseError(result.stderr.strip() or 'Runtime patch failed')

def prepare_build(tool,source,build,version,commit,pwsh):
    contract=snapshot_contract(source) if (source/MANIFEST).is_file() else None
    contract_name=contract['contract'] if contract else legacy_contract(tool,commit)
    build.mkdir()
    names=runtime_files(source)
    for name in TOOLING:
        p=tool/name; reject_links(p); dest=build/name; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(p,dest)
    # Work on a private runtime copy; source-suite checkout stays pristine.
    snapshot=build/'runtime-source'
    def export_disk(inputs):
        shutil.copyfile(inputs/MANIFEST,build/'source-runtime-contract.json')
        shutil.copyfile(inputs/EXPORTER,build/'export-runtime.ps1')
        return export_runtime(inputs,snapshot,build/'export-runtime.ps1',build/'source-runtime-contract.json','Disk',names,pwsh)

    if contract_name=='loa-runtime-v2':
        from source_compatibility import stage_review_inputs
        with tempfile.TemporaryDirectory(dir=build) as temp:
            inputs=Path(temp)
            stage_review_inputs(source,commit,inputs,contract)
            original={n:sha(inputs/n) for n in names}
            receipt=export_disk(inputs)
    else:
        original={n:sha(source/n) for n in names}
        if contract:receipt=export_disk(source)
    if not contract:
        snapshot.mkdir()
        for name in names:
            dest=snapshot/name; dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text((source/name).read_text(encoding='utf-8-sig'),encoding='utf-8',newline='\n')
        apply_runtime_patch(snapshot,(tool/'release-assets/secure-source.patch').resolve())
        # Frozen legacy credit adaptation. Contract sources are exported unchanged.
        for name in names:
            p=snapshot/name
            if p.suffix in ('.ps1','.psm1') and '# Developed entirely by Bruno Vijverman.' not in p.read_text(encoding='utf-8'):
                p.write_text('# Developed entirely by Bruno Vijverman.\n'+p.read_text(encoding='utf-8'),encoding='utf-8')
    for directory in ['modules','scenarios']:
        if {p.name for p in (source/directory).glob('*.ps*1')}!={p.name for p in (snapshot/directory).glob('*.ps*1')}:
            raise ReleaseError(f'Undeclared runtime script type in {directory}')
    count=len(list((snapshot/'scenarios').glob('*.ps1')))
    if count==0: raise ReleaseError('No assessment scenarios found')
    write_json(build/'snapshot-baseline.json',{n:sha(snapshot/n) for n in sorted(names)})
    configuration={'source_commit':commit,'version':version,'scenario_count':count,'runtime_files':len(names),
                   'source_hashes':original,'runtime_contract':contract_name,'tool_sha256':tool_input_hash(tool)}
    review_capability=contract.get('review_capability') if contract else None
    if review_capability is not None:
        if contract_name!='loa-runtime-v2' or receipt['files']!=original or review_capability['module'] not in original:
            raise ReleaseError('Review capability does not match verified export')
        from source_compatibility import verify_revision_export
        verify_revision_export(source,commit,snapshot,contract)
        configuration['capabilities']={'consultantReview':review_capability}
        configuration['review_menu_version']=1
    elif contract_name=='loa-runtime-v2':
        raise ReleaseError('Missing review capability')
    if contract:
        configuration['runtime_manifest_sha256']=sha(build/'source-runtime-contract.json')
        configuration['runtime_exporter_sha256']=sha(build/'export-runtime.ps1')
    write_json(build/'release-input.json',configuration)
    program=build/'launcher/Program.cs'
    if program.read_text().count('TimeSpan.FromMinutes(3)')!=2: raise ReleaseError('Secure three-minute heartbeat contract changed')
    extracted=set(re.findall(r'"((?:data|remediation)/[^"\r\n]+)"',program.read_text()))
    if extracted!=DATA: raise ReleaseError('Native extracted-data allowlist requires review')
    replace(program,'Secure edition 2026.11.06 (Windows x64)',f'Secure edition {version} (Windows x64)')
    replace(build/'test_launcher.py',"self.assertIn('2026.11.06',version.stdout)",f"self.assertIn('{version}',version.stdout)")
    apply_unicode_contract(build,tool)
    configuration['licensing']=apply_licence_contract(tool,build,review_capability)
    write_json(build/'release-input.json',configuration)
    csproj=build/'launcher/Launcher.csproj'
    content=csproj.read_text(encoding='utf-8')
    for tag,value in [('Version',version),('AssemblyVersion',version+'.0'),('FileVersion',version+'.0')]:
        content,n=re.subn(fr'<{tag}>[^<]+</{tag}>',f'<{tag}>{value}</{tag}>',content)
        if n!=1: raise ReleaseError('Version metadata contract changed')
    csproj.write_text(content,encoding='utf-8')
    for file in ['test-memory-load.ps1','verify-reports.ps1','prepare-verification.py']:
        p=build/file; s=p.read_text(encoding='utf-8'); s=s.replace('-ne 71',f'-ne {count}').replace('expected 71 scenarios',f'expected {count} scenarios').replace('Expected 71 scenarios',f'Expected {count} scenarios'); p.write_text(s,encoding='utf-8')
    replace(build/'prepare-verification.py',"Path(r'D:\\M365-LOA-v2\\tests')","(ROOT.parent/'source/tests')",2)
    replace(build/'prepare-verification.py',"Path(r'D:\\M365-LOA-v2\\tools\\Measure-AssessmentText.ps1')","(ROOT.parent/'source/tools/Measure-AssessmentText.ps1')")
    # Strong Pester completion checks, including discovery/container errors.
    verifier=build/'verify-memory-scenarios.ps1'
    pester_version=contract['manifest']['testModules']['Pester'] if contract else '5.7.1'
    replace(verifier,'Import-Module Pester -ErrorAction Stop',f'Import-Module Pester -RequiredVersion {pester_version} -ErrorAction Stop')
    replace(verifier,"$result=Invoke-Pester -Configuration $config", "$result=Invoke-Pester -Configuration $config\nif ($result.Result -ne 'Passed' -or $result.NotRunCount -gt 0 -or @($result.Containers | Where-Object { $_.ErrorRecord.Count -gt 0 -or $_.Result -notin @('Passed','Skipped') }).Count -gt 0) { throw 'In-memory suite discovery/completion failed' }")
    shutil.copyfile(tool/'release-assets/compare-report-results.ps1',build/'compare-report-results.ps1')
    for cache in ['dotnet-home','nuget-packages','nuget-http','nuget-scratch','nuget-plugins']:
        replace(build/'build.ps1',f"Join-Path $PSScriptRoot '{cache}'",f"Join-Path $env:LOA_BUILD_CACHE_ROOT '{cache}'")
    # Two report measurements load psutil from PYTHONPATH pointing at the maintained private dependency cache.
    return configuration

def validate_native_release(build,version,pwsh):
    launcher_log=(build.parent/'logs/launcher-tests.log').read_text(encoding='utf-8')
    expected_tests=sum(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name.startswith('test_') for n in ast.walk(ast.parse((build/'test_launcher.py').read_text(encoding='utf-8'))))
    match=re.search(r'Ran (\d+) tests? in ',launcher_log)
    if expected_tests<1 or not match or int(match.group(1))!=expected_tests or not re.search(r'^OK\s*$',launcher_log,re.M):
        raise ReleaseError('Launcher suite evidence is missing, incomplete, or skipped')
    scenarios=read_json(build/'scenario-verification.json')
    if scenarios['Failed'] or scenarios['Passed']<=0 or scenarios['Skipped']: raise ReleaseError('In-memory scenario suite failed/skipped')
    parity=read_json(build/'report-parity.json')
    if not parity.get('IdenticalCellValues') or not parity.get('IdenticalFormulas'): raise ReleaseError('Workbook parity failed')
    native=read_json(build/'secure-native-memory.json')
    if native['exit_code'] or native['report_verification']['ProprietaryScriptsExtracted']!=0 or native['report_verification']['DefaultDeliverables']!=3:
        raise ReleaseError('Native report fixture failed')
    binary=(build/'release-publish/M365-LOA.exe').read_bytes(); encrypted=(build/'launcher/payload.bin').read_bytes()
    pe=struct.unpack_from('<I',binary,0x3c)[0]
    if binary[pe:pe+4]!=b'PE\0\0' or struct.unpack_from('<H',binary,pe+4)[0]!=0x8664 or struct.unpack_from('<II',binary,pe+24+112+14*8)!=(0,0): raise ReleaseError('Release is not native Windows x64')
    if binary.count(encrypted)!=1: raise ReleaseError('Release payload mismatch')
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key_text=(build/'launcher/BuildInfo.cs').read_text()
    key=bytes(int(n) for n in re.search(r'new byte\[\] \{([^}]+)\}',key_text).group(1).split(','))
    clear=AESGCM(key).decrypt(encrypted[4:16],encrypted[32:]+encrypted[16:32],b'M365-LOA-Package-v1')
    manifest=read_json(build/'memory-manifest.json'); manifest['memory-loader.ps1']=sha(build/'memory-loader.ps1')
    with zipfile.ZipFile(io.BytesIO(clear)) as z:
        if len(z.namelist())!=len(manifest) or set(z.namelist())!=set(manifest): raise ReleaseError('Embedded payload file list mismatch')
        if any(hashlib.sha256(z.read(n)).hexdigest()!=h for n,h in manifest.items()): raise ReleaseError('Embedded payload content mismatch')
    if any(marker in binary for marker in [b'function Build-UserContext',b'function Build-UserRow',b'function Invoke-Scenarios']): raise ReleaseError('Plaintext source marker in release')
    script="$v=[Diagnostics.FileVersionInfo]::GetVersionInfo((Join-Path (Get-Location) 'release-publish/M365-LOA.exe')); $v | Select-Object ProductName,FileVersion,ProductVersion,LegalCopyright | ConvertTo-Json -Compress"
    props=json.loads(subprocess.check_output([pwsh,'-NoProfile','-Command',script],cwd=build,text=True,encoding='utf-8'))
    if props['ProductVersion']!=version or props['FileVersion']!=version+'.0' or props['ProductName']!='M365-LOA Secure' or props['LegalCopyright']!='© 2026 Bruno Vijverman': raise ReleaseError('Executable metadata mismatch')
    return {'launcher_tests':expected_tests,'memory_scenario_tests':scenarios['Passed'],'workbook_sheets':parity['CustomerWorkbookSheetsCompared'],'proprietary_scripts_extracted':0,'live_tenant_called':False}
