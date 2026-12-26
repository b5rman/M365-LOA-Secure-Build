# Developed entirely by Bruno Vijverman.
# This loader avoids extracting proprietary scripts; it does not disable PowerShell logging.
param([Parameter(Mandatory)][hashtable]$Files,[Parameter(Mandatory)][string]$RuntimeRoot,[ValidateSet(0,1)][int]$ReviewVersion=0)
$env:LOA_RUNTIME_HOST='MemoryV1'
$global:LoaMemoryFiles=$Files
$global:LoaMemoryScripts=@{}
$global:LoaMemoryModules=@{}
$global:LoaMemoryRoot=$RuntimeRoot
$global:LoaMemoryModuleRoot=Join-Path $RuntimeRoot 'modules'
$global:LoaMemoryPostprocessRoot=Join-Path $RuntimeRoot 'postprocess'
$global:LoaMemoryToolsRoot=Join-Path $RuntimeRoot 'tools'
$global:LoaMemoryScenarioRoot=Join-Path $RuntimeRoot 'scenarios'

$global:LoaMemoryReviewVersion=$ReviewVersion
# The launcher installs the optional price override before starting PowerShell.
$global:LoaMemoryPricingHash=$null
if($ReviewVersion -eq 1 -and $Files.ContainsKey('data/M365SkuPricing.csv')){
    $global:LoaMemoryPricingHash=(Get-FileHash -LiteralPath (Join-Path $RuntimeRoot 'data/M365SkuPricing.csv') -Algorithm SHA256 -ErrorAction Stop).Hash
}
function global:Get-LoaMemoryReviewCapability { $global:LoaMemoryReviewVersion }
function global:Get-LoaMemoryInventory {
    $inventory=@{}
    foreach($name in $global:LoaMemoryFiles.Keys) {
        if($name -eq 'memory-loader.ps1' -or $name -like 'verification/*'){continue}
        $content=$global:LoaMemoryFiles[$name]
        if($name -eq 'Invoke-M365LOA.ps1' -and $global:LoaMemoryFiles.ContainsKey('verification/original-entry.ps1')){
            $content=$global:LoaMemoryFiles['verification/original-entry.ps1']
        }
        $inventory[$name]=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([byte[]]$content))
        if($name -like 'data/*' -or $name -like 'remediation/*'){
            if($name -eq 'data/M365SkuPricing.csv' -and $global:LoaMemoryPricingHash){$inventory[$name]=$global:LoaMemoryPricingHash}
            $path=Join-Path $global:LoaMemoryRoot $name
            if((Get-FileHash -LiteralPath $path -Algorithm SHA256 -ErrorAction Stop).Hash -cne $inventory[$name]){
                throw 'Review reference data changed.'
            }
        }
    }
    return $inventory
}
function global:Import-LoaMemoryReview {
    if((Get-LoaMemoryReviewCapability) -ne 1){throw 'Review is unavailable in this package.'}
    Import-Module ImportExcel -ErrorAction Stop
    foreach($name in 'Helpers','TagDisplay','AssessmentText','RemediationText','RemediationEngine','ExcelWriter',
                      'ReportSnapshot','SecureReports','ReportReproduce','ConsultantReviewWorkbook','ConsultantReview'){
        Import-LoaMemoryModule "modules/$name.psm1"
    }
    if(!$global:LoaMemoryModules['modules/ConsultantReview.psm1'].ExportedFunctions.ContainsKey('Invoke-LoaConsultantReview')){
        throw 'Missing packaged review command.'
    }
}
function global:Invoke-LoaMemoryReview {
    param([Parameter(Mandatory)][ValidateSet('Validate','Apply')][string]$Operation,
          [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ConsultantReviewFolder,
          [string]$Destination,[int]$SupersedeRevision,[string]$CorrectionReason)
    if(($Operation -eq 'Apply') -ne $PSBoundParameters.ContainsKey('Destination') -or
       $PSBoundParameters.ContainsKey('SupersedeRevision') -ne $PSBoundParameters.ContainsKey('CorrectionReason') -or
       ($Operation -eq 'Validate' -and $PSBoundParameters.ContainsKey('CorrectionReason'))){
        throw 'Invalid review operation.'
    }
    Import-LoaMemoryReview
    $command=$global:LoaMemoryModules['modules/ConsultantReview.psm1'].ExportedFunctions['Invoke-LoaConsultantReview']
    & $command @PSBoundParameters
}
function global:Test-LoaMemoryFile([string]$Name) {
    $global:LoaMemoryFiles.ContainsKey($Name.Replace('\','/'))
}
function global:Get-LoaMemoryText([string]$Name) {
    $key=$Name.Replace('\','/')
    if(-not $global:LoaMemoryFiles.ContainsKey($key)) {throw "Packaged code missing: $key"}
    [Text.Encoding]::UTF8.GetString($global:LoaMemoryFiles[$key]).TrimStart([char]0xfeff)
}
function global:Get-LoaMemoryScript([string]$Name) {
    $key=$Name.Replace('\','/')
    if(-not $global:LoaMemoryScripts.ContainsKey($key)) {
        $global:LoaMemoryScripts[$key]=[scriptblock]::Create((Get-LoaMemoryText $key))
    }
    $global:LoaMemoryScripts[$key]
}
function global:Import-LoaMemoryModule([string]$Name) {
    $key=$Name.Replace('\','/')
    if(-not $global:LoaMemoryModules.ContainsKey($key)) {
        $moduleName=[IO.Path]::GetFileNameWithoutExtension($key)
        $module=New-Module -Name $moduleName -ScriptBlock (Get-LoaMemoryScript $key)
        $global:LoaMemoryModules[$key]=$module
    }
    $global:LoaMemoryModules[$key] | Import-Module -Global -DisableNameChecking
}
function global:Get-LoaMemoryScenarioFiles {
    foreach($name in @($global:LoaMemoryFiles.Keys | Where-Object {$_ -match '^scenarios/[^/]+\.ps1$'} | Sort-Object)) {
        [pscustomobject]@{Name=[IO.Path]::GetFileName($name);FullName=$name}
    }
}
function global:Convert-LoaMemoryArguments([scriptblock]$Script,[string[]]$Arguments) {
    $parameters=[ordered]@{}
    foreach($parameter in $Script.Ast.ParamBlock.Parameters) {
        $parameters[$parameter.Name.VariablePath.UserPath]=($parameter.StaticType -eq [System.Management.Automation.SwitchParameter])
    }
    foreach($name in @('Verbose','Debug','WhatIf','Confirm')) {if(-not $parameters.Contains($name)){$parameters[$name]=$true}}
    foreach($name in @('ErrorAction','WarningAction','InformationAction','ProgressAction','ErrorVariable','WarningVariable','InformationVariable','OutVariable','OutBuffer','PipelineVariable')) {if(-not $parameters.Contains($name)){$parameters[$name]=$false}}
    $bound=@{}
    $position=0
    $declared=@($Script.Ast.ParamBlock.Parameters | ForEach-Object {$_.Name.VariablePath.UserPath})
    for($i=0;$i -lt $Arguments.Count;$i++) {
        $argument=$Arguments[$i]
        if($argument -match '^-(?<name>[a-zA-Z][\w]*)(?::(?<boolean>\$?(?:true|false)))?$') {
            $name=$Matches.name
            $boolean=$Matches.boolean
            $matchesName=@($parameters.Keys | Where-Object {$_ -ieq $name})
            if(-not $matchesName.Count){$matchesName=@($parameters.Keys | Where-Object {$_.StartsWith($name,[StringComparison]::OrdinalIgnoreCase)})}
            if($matchesName.Count -ne 1){throw "Unknown or ambiguous audit parameter: -$name"}
            $name=$matchesName[0]
            if($bound.ContainsKey($name)){throw "Audit parameter supplied twice: -$name"}
            if($parameters[$name]) {$bound[$name]=(-not $boolean -or $boolean.TrimStart('$') -ieq 'true')}
            else {
                if($boolean){throw "Boolean switch syntax is not valid for -$name"}
                if(++$i -ge $Arguments.Count){throw "Missing value for -$name"}
                $bound[$name]=$Arguments[$i]
            }
        } else {
            if($argument.StartsWith('-') -and $argument -notmatch '^-[0-9]'){throw "Invalid audit parameter: $argument"}
            while($position -lt $declared.Count -and $bound.ContainsKey($declared[$position])){$position++}
            if($position -ge $declared.Count){throw 'Too many audit arguments'}
            $bound[$declared[$position++]]=$argument
        }
    }
    return $bound
}
# Dot-source shared classes before dependent scriptblocks are compiled. The loader
# itself must be dot-sourced into the dedicated child PowerShell session.
if(Test-LoaMemoryFile 'modules/Classes.psm1') { . (Get-LoaMemoryScript 'modules/Classes.psm1') }
