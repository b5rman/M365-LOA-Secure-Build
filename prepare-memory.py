"""Create distribution-only loader adaptations from an immutable source snapshot."""
from pathlib import Path
import hashlib,json,re,uuid
from runtime_export import export_runtime
from source_compatibility import no_links, parse_json
ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'runtime-source'
DEST=ROOT/'memory-source'
manifest=json.loads((ROOT/'snapshot-baseline.json').read_text())
# Contract-bearing source owns its AST adaptation. Keep the historic adapter
# below only for explicitly pinned legacy releases selected by prepare_build.
if (ROOT/'source-runtime-contract.json').is_file():
    for name,digest in manifest.items():
        no_links(SOURCE/name)
        if hashlib.sha256((SOURCE/name).read_bytes()).hexdigest()!=digest:raise ValueError('Runtime snapshot hash mismatch: '+name)
    pending=ROOT/('memory-export-'+uuid.uuid4().hex)
    row=export_runtime(SOURCE,pending,ROOT/'export-runtime.ps1',ROOT/'source-runtime-contract.json','Memory',set(manifest))
    # Only replace this build's own verified output. Reject unexpected paths or
    # links before removing anything; never recurse through a reparse point.
    no_links(DEST)
    if DEST.exists():
        if DEST.resolve().parent!=ROOT.resolve():raise ValueError('Unexpected memory output boundary')
        entries=list(DEST.rglob('*'))
        for item in entries:no_links(item)
        if {p.relative_to(DEST).as_posix() for p in entries if p.is_file()}!=set(manifest):raise ValueError('Unexpected files in previous memory export')
        for item in sorted(entries,key=lambda p:len(p.parts),reverse=True):
            if item.is_file():item.unlink()
            else:item.rmdir()
        DEST.rmdir()
    pending.rename(DEST)
    (ROOT/'memory-manifest.json').write_text(json.dumps(row['files'],indent=2),encoding='utf-8')
    version=parse_json((ROOT/'source-runtime-contract.json').read_text(encoding='utf-8-sig'))['schemaVersion']
    print(json.dumps({'files':len(row['files']),'runtime_contract':f'loa-runtime-v{version}'}))
    raise SystemExit(0)

def replace_once(text,old,new):
    assert text.count(old)==1, f'Expected one adaptation anchor: {old[:90]}'
    return text.replace(old,new,1)
changed=[]
for name,digest in manifest.items():
    raw=(SOURCE/name).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==digest,name
    if name.endswith(('.ps1','.psm1')):
        s=raw.decode('utf-8-sig').replace('\r\n','\n')
        before=s
        s=re.sub(r'(?m)^using module [^\n]*Classes\.psm1\s*$', '', s)
        pattern=r'(?m)^([ \t]*)Import-Module "(?:\$PSScriptRoot|\$repoRoot)\\(?:modules\\)?([^"\\]+\.psm1)"[^\n]*$'
        s=re.sub(pattern,lambda m:m[1]+"Import-LoaMemoryModule 'modules/"+m[2]+"'",s)
        if name=='modules/ScenarioEngine.psm1':
            s=replace_once(s,'if (-not (Test-Path $Path)) {',"if (-not (Get-LoaMemoryScenarioFiles)) {")
            s=replace_once(s,"$scenarioFiles = Get-ChildItem -Path $Path -Filter '*.ps1' | Sort-Object Name",'$scenarioFiles = @(Get-LoaMemoryScenarioFiles)')
            s=replace_once(s,'$scenario = & $file.FullName','$scenario = & (Get-LoaMemoryScript $file.FullName)')
        if name=='Invoke-M365LOA.ps1':
            s=replace_once(s,'Test-Path -LiteralPath (Join-Path $PSScriptRoot "postprocess/$reportScript") -PathType Leaf','Test-LoaMemoryFile "postprocess/$reportScript"')
            s=replace_once(s,'foreach ($sf in Get-ChildItem "$PSScriptRoot\\scenarios\\*.ps1") {','foreach ($sf in Get-LoaMemoryScenarioFiles) {')
            s=replace_once(s,"Select-String -Path $sf.FullName -Pattern '\\.Tag\\s*=' -AllMatches","Select-String -InputObject (Get-LoaMemoryText $sf.FullName) -Pattern '\\.Tag\\s*=' -AllMatches")
            for report in ('M365-Heatmap','M365-SummaryXLS','M365-RemediationPlan'):
                s=replace_once(s,f"& (Join-Path $PSScriptRoot 'postprocess/{report}.ps1')",f"& (Get-LoaMemoryScript 'postprocess/{report}.ps1')")
        if name=='tools/Invoke-AuditLogProbe.ps1':
            s=replace_once(s,'Import-Module (Join-Path (Join-Path $repoRoot \'modules\') "$moduleName.psm1") -Force -DisableNameChecking -ErrorAction Stop','Import-LoaMemoryModule "modules/$moduleName.psm1"')
        rootvar={'modules':'LoaMemoryModuleRoot','postprocess':'LoaMemoryPostprocessRoot','tools':'LoaMemoryToolsRoot'}.get(name.split('/')[0],'LoaMemoryRoot')
        s=s.replace('$PSScriptRoot','$global:'+rootvar)
        if s!=before: changed.append(name)
        raw=s.encode('utf-8')
    dest=DEST/name
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_bytes(raw)
out={p.relative_to(DEST).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in DEST.rglob('*') if p.is_file()}
assert set(out)==set(manifest)
(ROOT/'memory-manifest.json').write_text(json.dumps(out,indent=2))
print(json.dumps({'files':len(out),'loading_adaptations':changed}))
