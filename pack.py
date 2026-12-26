from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import hashlib, io, json, os, shutil, sys, zipfile

ROOT=Path(__file__).resolve().parent
review = None
fixture='--fixture' in sys.argv
report_fixture='--report-fixture' in sys.argv
assert not (fixture and report_fixture)
project=ROOT/('fixture-launcher' if fixture else 'report-fixture-launcher' if report_fixture else 'launcher')
project.mkdir(exist_ok=True)
if report_fixture:
    for n in ['Program.cs','Launcher.csproj']:shutil.copy2(ROOT/'launcher'/n,project/n)
if fixture:
    for n in ['Program.cs','Launcher.csproj']:shutil.copy2(ROOT/'launcher'/n,project/n)
    script=r'''param(
        [string]$OutputFolder = (Join-Path $env:LOA_DISTRIBUTION_ROOT 'output'),
        [string]$PriorReportPath = '', [switch]$SkipCompliance, [int]$ExitCode = 0, [int]$DelaySeconds = 0, [int]$Days = 7, [string]$JunctionTarget = '', [switch]$EmitNonTerminatingError
    )
    $runtime=if ($global:LoaMemoryRoot) { $global:LoaMemoryRoot } elseif ($PSScriptRoot.EndsWith('tools')) { Split-Path -Parent $PSScriptRoot } else { $PSScriptRoot }
    if($EmitNonTerminatingError) {Write-Error 'Synthetic nonterminating error'; Write-Output 'CONTINUED_AFTER_ERROR'}
    $ErrorActionPreference='Stop'
    if ($JunctionTarget) { New-Item -ItemType Junction -Path (Join-Path $runtime 'outside-link') -Target $JunctionTarget | Out-Null }
    $resolved=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputFolder)
    [IO.Directory]::CreateDirectory($resolved) | Out-Null
    [IO.File]::WriteAllText((Join-Path $resolved 'persistent.txt'),'customer output')
    $config=Join-Path $runtime 'LOA-Connection.json'
    $engagement=Join-Path $runtime 'LOA-Engagement.json'
    $result=@{
        Runtime=$runtime;Output=$resolved;Cwd=(Get-Location).Path;Prior=$PriorReportPath;PowerShellVersion=$PSVersionTable.PSVersion.ToString()
        SourceFiles=@(Get-ChildItem -LiteralPath $runtime -Recurse -File | Where-Object Extension -In '.ps1','.psm1','.psd1').Count
        SkipCompliance=[bool]$SkipCompliance;Days=$Days;Mode=$(if ($global:LoaMemoryEntry -like 'tools/*' -or $PSScriptRoot.EndsWith('tools')) {'probe'} else {'audit'})
        Connection=$(if (Test-Path -LiteralPath $config) {(Get-Content -LiteralPath $config -Raw | ConvertFrom-Json).Marker} else {''})
        Rate=$(if (Test-Path -LiteralPath $engagement) {(Get-Content -LiteralPath $engagement -Raw | ConvertFrom-Json).HourlyRateEUR} else {0})
        Pricing=(Get-Content -LiteralPath (Join-Path $runtime 'data/M365SkuPricing.csv') -Raw).Trim()
    }
    Write-Output ('FIXTURE:' + ($result | ConvertTo-Json -Compress))
    if ($DelaySeconds -gt 0) { Start-Sleep -Seconds $DelaySeconds }
    exit $ExitCode
    '''
    files={'Invoke-M365LOA.ps1':script.encode(),'tools/Invoke-AuditLogProbe.ps1':script.encode(),'data/M365SkuPricing.csv':b'embedded pricing'}
else:
    source=ROOT/'memory-source'
    files={p.relative_to(source).as_posix():p.read_bytes() for p in source.rglob('*') if p.is_file()}
    receipt=json.loads((ROOT/'memory-manifest.json').read_text())
    if receipt != {name:hashlib.sha256(data).hexdigest() for name,data in files.items()}:
        raise ValueError('Memory payload differs from verified export')
    contract=ROOT/'source-runtime-contract.json'
    if contract.exists():
        from source_compatibility import validate_manifest, parse_json, MEMORY_TESTS, MANIFEST, EXPORTER
        doc=parse_json(contract.read_text(encoding='utf-8-sig'))
        available=set(files)|MEMORY_TESTS|{MANIFEST,EXPORTER,'tools/Invoke-LoaSuite.ps1'}
        validated=validate_manifest(doc,available)
        if set(validated['files'])!=set(files):
            raise ValueError('Memory inventory differs from runtime contract')
        review=validated.get('review_capability')
    release=json.loads((ROOT/'release-input.json').read_text())
    if release.get('capabilities',{}).get('consultantReview')!=review:
        raise ValueError('Release and runtime review capability differ')
    if review and hashlib.sha256(contract.read_bytes()).hexdigest()!=release['runtime_manifest_sha256']:
        raise ValueError('Review contract changed after verification')
    if report_fixture:
        files['verification/original-entry.ps1']=files['Invoke-M365LOA.ps1']
        files['Invoke-M365LOA.ps1']=(ROOT/'report-fixture-entry.ps1').read_bytes()
files['memory-loader.ps1']=(ROOT/'memory-loader.ps1').read_bytes()
(project/'bootstrap.ps1').write_bytes((ROOT/'bootstrap.ps1').read_bytes())
buffer=io.BytesIO()
with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    for name,content in sorted(files.items()):z.writestr(name,content)
key=AESGCM.generate_key(bit_length=256)
nonce=os.urandom(12)
cipher=AESGCM(key).encrypt(nonce,buffer.getvalue(),b'M365-LOA-Package-v1')
(project/'payload.bin').write_bytes(b'LOA1'+nonce+cipher[-16:]+cipher[:-16])
(project/'BuildInfo.cs').write_text('internal static class BuildInfo { internal static readonly byte[] Key = new byte[] {'+','.join(str(b) for b in key)+'}; internal const int FileCount = '+str(len(files))+'; }',encoding='utf-8')
if review:
    with (project/'BuildInfo.cs').open('a',encoding='utf-8') as output:
        output.write('\ninternal static partial class Program { static partial void EnableReview(ref bool enabled) => enabled = true; }\n')
print(json.dumps({'kind':'fixture' if fixture else 'report-fixture' if report_fixture else 'release','payload_files':len(files),'encrypted_bytes':len(cipher)+16}))
