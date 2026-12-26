using module .\runtime-source\modules\Classes.psm1
param([string]$PackageRoot = (Join-Path $PSScriptRoot 'runtime-source'))
$ErrorActionPreference = 'Stop'
$env:LOA_OUTPUT_PROFILE = 'Secure'
$verificationRoot = Join-Path $PSScriptRoot ('verification-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$null = New-Item -ItemType Directory -Path $verificationRoot
$parsed = 0
foreach ($file in Get-ChildItem -LiteralPath $PackageRoot -Recurse -File | Where-Object Extension -In '.ps1', '.psm1') {
    $parseErrors = $null
    $null = [System.Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$null, [ref]$parseErrors)
    if ($parseErrors.Count -gt 0) { throw "Parse failure in $($file.FullName): $parseErrors" }
    $parsed++
}
Import-Module "$PackageRoot/modules/Helpers.psm1" -Force -DisableNameChecking
Import-Module "$PackageRoot/modules/ScenarioEngine.psm1" -Force -DisableNameChecking
Import-Module "$PackageRoot/modules/OutputWriter.psm1" -Force -DisableNameChecking
Import-Module "$PackageRoot/modules/ExcelWriter.psm1" -Force -DisableNameChecking
$scenarios = @(Import-Scenarios -Path "$PackageRoot/scenarios")
if ($scenarios.Count -ne 71) { throw "Expected 71 scenarios, got $($scenarios.Count)" }
$skuData = Initialize-SkuData -ScriptRoot $PackageRoot
if ($skuData.MonthlyPrices.Count -eq 0 -or $skuData.SuiteIncludes.Count -eq 0) { throw 'SKU data failed to load' }

$entryText = Get-Content -LiteralPath "$PackageRoot/Invoke-M365LOA.ps1" -Raw
# The synthetic harness runs only the report blocks, outside the entry point's
# module setup. Load the presentation functions used by newer report snapshots.
if ($entryText.Contains('AssessmentText.psm1')) {
    if ($env:LOA_RUNTIME_HOST -eq 'MemoryV1') {
        Import-LoaMemoryModule 'modules/AssessmentText.psm1'
    } else {
        Import-Module "$PackageRoot/modules/AssessmentText.psm1" -Force -DisableNameChecking
    }
}
function Read-Block([string]$Start, [string]$End) {
    $from = $entryText.IndexOf($Start,[StringComparison]::Ordinal)
    if ($Start -eq '# Customer deliverables.' -and
        ($from -lt 0 -or $entryText.LastIndexOf($Start,[StringComparison]::Ordinal) -ne $from -or
         $entryText.IndexOf($End,[StringComparison]::Ordinal) -le $from -or
         $entryText.LastIndexOf($End,[StringComparison]::Ordinal) -ne $entryText.IndexOf($End,[StringComparison]::Ordinal))) {
        throw 'Customer report markers must occur once, in order.'
    }
    $to = $entryText.IndexOf($End, $from)
    if ($from -lt 0 -or $to -lt 0) { throw "Missing verification anchor: $Start" }
    # ScriptBlock.Create has no file path; point its automatic root references at the actual package.
    return $entryText.Substring($from, $to - $from).Replace('$PSScriptRoot', '$PackageRoot')
}
$setupBlock = [scriptblock]::Create((Read-Block '# Distribution output setup:' '# End distribution output setup.'))
$xlsxEnd = if ($entryText.Contains('# End XLSX workbook.')) { '# End XLSX workbook.' } else { '# Customer deliverables.' }
$xlsxBlock = [scriptblock]::Create((Read-Block '# XLSX workbook' $xlsxEnd))
$reportsBlock = [scriptblock]::Create((Read-Block '# Customer deliverables.' '# End customer deliverables.'))

$rows = foreach ($number in 1..3) {
    $ctx = [UserContext]::new()
    $ctx.UPN = "user$number@example.invalid"
    $ctx.DisplayName = "Synthetic User $number"
    $ctx.Department = 'Synthetic IT'
    $ctx.UserType = 'Member'
    $ctx.IsAccountEnabled = $number -ne 1
    $ctx.IsLicensed = $true
    $ctx.AssignedSkus = 'SPE_E3'
    $ctx.LicenseFriendly = 'Microsoft 365 E3'
    $ctx.SkuList = @('SPE_E3')
    $ctx.MonthlyCost = 36
    $ctx.AnnualCost = 432
    $ctx.LicenseAssignmentPath = 'Direct'
    $ctx.EmailIntensity = 'Medium'
    $ctx.TeamsIntensity = 'Medium'
    $ctx.DesktopApps = @()
    $ctx.WebApps = @()
    $ctx.MobileApps = @()
    $recs = @()
    $category = 'No Findings'
    if ($number -eq 1) {
        $rec = [Recommendation]::new()
        $rec.Tag = 'DISABLED_ACCOUNT'
        $rec.Category = 'Disabled Account'
        $rec.Priority = 10
        $rec.Tier = 1
        $rec.Confidence = 'High'
        $rec.Text = 'Review whether this disabled account still needs its assigned licence.'
        $rec.Savings = 432
        $recs = @($rec)
        $category = 'Disabled Account'
    }
    Build-UserRow -Context $ctx -Recommendations $recs -PrimaryCategory $category -SkuInventoryData @{
        LkpCloudPcType = @{}; LkpCloudPcLastActive = @{}; LkpCloudPcDeviceName = @{}
        CloudLicensingData = $null; UserDisabledPlansMap = @{}
    }
}
$summary = @(
    [pscustomobject]@{ Tier = 'Overview'; Category = 'Total Annual M365 Spend'; Users = 3; 'Annual Amount (EUR)' = 1296; 'Pct of Spend' = '' }
    [pscustomobject]@{ Tier = 'Overview'; Category = 'Estimated Optimization Potential'; Users = 1; 'Annual Amount (EUR)' = 432; 'Pct of Spend' = '33.3%' }
    [pscustomobject]@{ Tier = 'Tier 1'; Category = 'Disabled Account'; Users = 1; 'Annual Amount (EUR)' = 432; 'Pct of Spend' = '33.3%' }
)

function Invoke-SyntheticRun([switch]$OmitWorkbook, [switch]$SkipHeatmap) {
    $AssessmentTextMode = 'Reviewed'
    $PSScriptRoot = $PackageRoot
    $OutputFolder = Join-Path $verificationRoot 'runs'
    . $setupBlock
    $ts = Get-Date -Format 'yyyyMMdd_HHmmss'
    $userRows = @($rows)
    $summaryRows = $summary
    $mainCsvPath = Join-Path $OutputFolder "M365_LicenseOptimization_$ts.csv"
    $userRows | Export-Csv -LiteralPath $mainCsvPath -NoTypeInformation
    $summaryRows | Export-Csv -LiteralPath (Join-Path $OutputFolder "M365_ExecutiveSummary_$ts.csv") -NoTypeInformation
    $WordStyle = 'Classic'
    $ReportPeriod = 'D30'
    if (-not $OmitWorkbook) {
        . $xlsxBlock
        if ($entryText.Contains('$secureOutput.ReportSnapshot=$_reportView')) {
            if ($null -eq $_reportView) { throw 'Report snapshot missing' }
            $secureOutput.ReportSnapshot=$_reportView
        }
    }
    $NoHeatmap = [bool]$SkipHeatmap
    $tenantDisplayName = 'Synthetic Test Tenant'
    . $reportsBlock
    [pscustomobject]@{
        RunFolder = $runFolder
        Deliverables = $deliverablesFolder
        Working = $OutputFolder
        Errors = @($deliverableErrors.ToArray())
    }
}

$first = Invoke-SyntheticRun
if ($first.Errors.Count -ne 0) { throw ($first.Errors -join '; ') }
$files = @(Get-ChildItem -LiteralPath $first.Deliverables -File)
if ($files.Count -ne 3) { throw "Expected three deliverables, got $($files.Count)" }
if (@(Get-ChildItem -LiteralPath $first.RunFolder -Recurse -Force |
      Where-Object Name -Match 'ConsultantReview|receipt\.json|manifest\.json|private-review').Count) {
    throw 'Ordinary customer report generation created private review state.'
}
$htmlFile = @($files | Where-Object Extension -EQ '.html')[0]
$xlsxFile = @($files | Where-Object Extension -EQ '.xlsx')[0]
$html = Get-Content -LiteralPath $htmlFile.FullName -Raw
if ($html -notmatch 'user1@example.invalid') { throw 'Synthetic user missing from heatmap' }
$workbookRows = @(Import-Excel -Path $xlsxFile.FullName -WorksheetName 'User Report')
if ($workbookRows.Count -ne 3) { throw 'Customer workbook lost synthetic users' }
if ($workbookRows[0].PSObject.Properties.Name -contains 'Savings Breakdown') { throw 'Customer-only column filtering failed' }
if ($html -match 'Developed entirely by Bruno Vijverman') { throw 'Source credit leaked into report' }

$nodeChecks = 0
if (Get-Command node -ErrorAction SilentlyContinue) {
    foreach ($scriptMatch in [regex]::Matches(((@($files | Where-Object Extension -EQ '.html') | ForEach-Object { Get-Content -LiteralPath $_.FullName -Raw }) -join [Environment]::NewLine), '(?s)<script\b[^>]*>(.*?)</script>')) {
        $scriptContent = $scriptMatch.Groups[1].Value
        if ([string]::IsNullOrWhiteSpace($scriptContent)) { continue }
        $jsFile = Join-Path $verificationRoot "inline-$nodeChecks.js"
        Set-Content -LiteralPath $jsFile -Value $scriptContent -Encoding utf8
        & node --check $jsFile
        if ($LASTEXITCODE -ne 0) { throw 'Generated JavaScript does not parse' }
        $nodeChecks++
    }
}

$second = Invoke-SyntheticRun -SkipHeatmap
if ($second.Errors.Count -ne 0 -or $second.RunFolder -eq $first.RunFolder) { throw 'Repeat-run isolation failed' }
$secondFiles = @(Get-ChildItem -LiteralPath $second.Deliverables -File)
if ($secondFiles.Count -ne 2 -or @($secondFiles | Where-Object Extension -EQ '.xlsx').Count -ne 1) { throw 'NoHeatmap opt-out failed' }
$failed = Invoke-SyntheticRun -OmitWorkbook -SkipHeatmap
if ($failed.Errors.Count -ne 1 -or @(Get-ChildItem -LiteralPath $failed.Deliverables -File).Count -ne 1) { throw 'Missing workbook was not reported accurately' }

# Preflight is executed without any tenant authentication. Hide ImportExcel to prove it fails early.
$preflightError = $null
try {
    $contextCommand = Get-Command New-LoaSecureOutputContext -ErrorAction SilentlyContinue
    if ($contextCommand) {
        # The source-owned preflight executes in its module session state.
        & $contextCommand.Module {
            param($SourceRoot, $Destination)
            function script:Get-Module { param([switch]$ListAvailable, $Name) return $null }
            try { New-LoaSecureOutputContext -OutputFolder $Destination -ScriptRoot $SourceRoot }
            finally { Remove-Item Function:\script:Get-Module }
        } $PackageRoot (Join-Path $verificationRoot 'missing-module')
    } else {
        & {
            $OutputFolder = Join-Path $verificationRoot 'missing-module'
            function Get-Module { param([switch]$ListAvailable, $Name) return $null }
            . $setupBlock
        }
    }
} catch { $preflightError = $_.Exception.Message }
if ($preflightError -notlike 'ImportExcel is required*') { throw "Missing-module preflight failed: $preflightError" }

$result = [ordered]@{
    ParsedPowerShellFiles = $parsed
    LoadedScenarios = $scenarios.Count
    SkuPrices = $skuData.MonthlyPrices.Count
    CustomerRows = $workbookRows.Count
    DefaultDeliverables = $files.Count
    GeneratedJavaScriptChecks = $nodeChecks
    RepeatRunIsolation = $true
    NoHeatmap = $true
    MissingWorkbookDetected = $true
    MissingImportExcelDetected = $true
    LiveTenantCalled = $false
    EvidenceFolder = $verificationRoot
}
$result | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $verificationRoot 'result.json')
$result | ConvertTo-Json
