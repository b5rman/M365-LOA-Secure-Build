from pathlib import Path
import re,shutil,json
from runtime_export import export_runtime
from source_compatibility import no_links
ROOT=Path(__file__).resolve().parent
s=(ROOT/'verify-reports.ps1').read_text(encoding='utf-8-sig')
start=s.index('$entryText =')
prefix='''param([string]$PackageRoot = (Join-Path $PSScriptRoot 'memory-report-runtime'))
$ErrorActionPreference='Stop'
$env:LOA_OUTPUT_PROFILE='Secure'
. "$PSScriptRoot/test-memory-load.ps1" -RuntimeRoot $PackageRoot
$skuData=$sku
$verificationRoot=Join-Path $PSScriptRoot ('memory-verification-'+[guid]::NewGuid().ToString('N').Substring(0,8))
[IO.Directory]::CreateDirectory($verificationRoot)|Out-Null
$parsed=0
foreach($name in $global:LoaMemoryFiles.Keys | Where-Object {$_ -match '\\.ps(m|d)?1$'}) {
    $null=Get-LoaMemoryScript $name
    $parsed++
}
'''
s=prefix+s[start:]
s=s.replace('$entryText = Get-Content -LiteralPath "$PackageRoot/Invoke-M365LOA.ps1" -Raw',"$entryText = Get-LoaMemoryText 'Invoke-M365LOA.ps1'")
s=s.replace('SkuPrices = $skuData.MonthlyPrices.Count','SkuPrices = $sku.MonthlyPrices.Count')
s=s.replace('LiveTenantCalled = $false','LiveTenantCalled = $false\n    ProprietaryScriptsExtracted = @(Get-ChildItem $PackageRoot -Recurse -File | Where-Object Extension -In \'.ps1\',\'.psm1\',\'.psd1\').Count')
(ROOT/'verify-memory-reports.ps1').write_text(s,encoding='utf-8')
native_prefix='''param([string]$OutputFolder=(Join-Path $env:LOA_DISTRIBUTION_ROOT 'fixture-output'))
$ErrorActionPreference='Stop'
$env:LOA_OUTPUT_PROFILE='Secure'
$PackageRoot=$global:LoaMemoryRoot
$verificationRoot=$OutputFolder
[IO.Directory]::CreateDirectory($verificationRoot)|Out-Null
foreach($moduleName in @('Helpers','ScenarioEngine','UserContext','OutputWriter','ExcelWriter','SummaryEngine')) {Import-LoaMemoryModule "modules/$moduleName.psm1"}
$scenarios=@(Import-Scenarios -Path (Join-Path $PackageRoot 'scenarios'))
if($scenarios.Count -ne 71){throw 'Scenario count mismatch'}
$sku=Initialize-SkuData -ScriptRoot $PackageRoot
$skuData=$sku
$parsed=0
foreach($name in $global:LoaMemoryFiles.Keys | Where-Object {$_ -match '\\.ps(m|d)?1$'}) {$null=Get-LoaMemoryScript $name;$parsed++}
'''
if (ROOT/'release-input.json').is_file() and json.loads((ROOT/'release-input.json').read_text()).get('capabilities',{}).get('consultantReview'):
    native_prefix+="""
if ((Get-LoaMemoryReviewCapability) -ne 1) {throw 'Expected review-capable native fixture'}
Import-LoaMemoryReview
foreach ($command in 'Invoke-LoaConsultantReview','Read-LoaReproduceArchive','New-LoaReproduceStage','Invoke-LoaSecureReviewRender') {
    if (!(Get-Command $command -CommandType Function -ErrorAction SilentlyContinue)) {throw "Missing review export $command"}
}
"""
native=native_prefix+s[s.index('$entryText ='):]
native=native.replace("$entryText = Get-LoaMemoryText 'Invoke-M365LOA.ps1'","$entryText = Get-LoaMemoryText 'verification/original-entry.ps1'")

(ROOT/'report-fixture-entry.ps1').write_text(native,encoding='utf-8')
tests=ROOT/'scenario-tests'
tests.mkdir(exist_ok=True)
reference=ROOT/'test-reference'
shutil.copytree(ROOT/'runtime-source',reference,dirs_exist_ok=True)
(reference/'tests').mkdir(exist_ok=True)
# Scenario tests dot-source shared fixtures relative to the reference tests.
# Keep them outside both the executable payload and Pester's discovery directory.
helper_root=Path(r'D:\M365-LOA-v2\tests')
no_links(helper_root)
for helper in helper_root.iterdir():
    if helper.name.lower().endswith(('.psm1', 'fixtures.ps1')):
        no_links(helper)
        if not helper.is_file():
            raise ValueError(f'Expected a regular test helper: {helper.name}')
        shutil.copy2(helper,reference/'tests'/helper.name)
shutil.copy2(Path(r'D:\M365-LOA-v2\tools\Measure-AssessmentText.ps1'),reference/'tools/Measure-AssessmentText.ps1')
if (ROOT/'source-runtime-contract.json').is_file():
    contract=json.loads((ROOT/'source-runtime-contract.json').read_text(encoding='utf-8-sig'))
    for name in contract['memoryTestFiles']:
        target=reference/name;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT.parent/'source'/name,target)
    export_runtime(ROOT.parent/'source',tests,ROOT/'export-runtime.ps1',ROOT/'source-runtime-contract.json','MemoryTests',set(contract['memoryTestFiles']))
    print('Prepared source-owned memory verification tests and isolated report checks')
    raise SystemExit(0)

# Only pinned legacy sources use their historical test adapter below.
for name in ('Classes.Tests.ps1','Scenarios.Tests.ps1','ScenarioEngine.Tests.ps1'):
    source=(Path(r'D:\M365-LOA-v2\tests')/name).read_text(encoding='utf-8-sig')
    (reference/'tests'/name).write_text(source,encoding='utf-8')
    source=re.sub(r'(?m)^using module[^\n]+\n','',source)
    source=re.sub(r'(?m)^(\s*)Import-Module "\$PSScriptRoot\\\.\.\\modules\\([^"\\]+\.psm1)"[^\n]*$',lambda m:m[1]+"Import-LoaMemoryModule 'modules/"+m[2]+"'",source)
    source=source.replace('$PSScriptRoot','$global:LoaReferenceTestsRoot')
    if name=='ScenarioEngine.Tests.ps1':
        anchor="    }\n\n    It 'Loads valid scenarios sorted by Priority'"
        assert source.count(anchor)==1
        addition='''        # Adapt filesystem fixtures to the new package-backed loader contract.
        $script:savedMemoryFiles=$global:LoaMemoryFiles
        $script:savedMemoryScripts=$global:LoaMemoryScripts
        $global:LoaMemoryFiles=@{}
        $global:LoaMemoryScripts=@{}
        foreach($file in Get-ChildItem $tempDir -Filter '*.ps1') {
            $global:LoaMemoryFiles['scenarios/'+$file.Name]=[IO.File]::ReadAllBytes($file.FullName)
        }
    }
    AfterAll {
        $global:LoaMemoryFiles=$script:savedMemoryFiles
        $global:LoaMemoryScripts=$script:savedMemoryScripts
    }

    It 'Loads valid scenarios sorted by Priority' '''
        source=source.replace(anchor,addition.rstrip())
        old="""    It 'Throws on non-existent directory' {
        { Import-Scenarios -Path 'C:\\does\\not\\exist' } | Should -Throw
    }"""
        new="""    It 'Throws when the package has no scenarios' {
        $saved=$global:LoaMemoryFiles
        try { $global:LoaMemoryFiles=@{}; { Import-Scenarios -Path $tempDir } | Should -Throw }
        finally {$global:LoaMemoryFiles=$saved}
    }"""
        assert old in source
        source=source.replace(old,new)
    (tests/name).write_text(source,encoding='utf-8')
print('Prepared isolated report and scenario checks')
