#Requires -Version 7.2
[CmdletBinding()]
param(
    [string]$ProbeManifest='C:\ProgramData\M365-LOA-Secure-Runner\isolation-probes.json',
    [string]$ResultPath,
    [ValidatePattern('^[a-f0-9]{32}$')][string]$RequestId
)
$ErrorActionPreference='Stop'
function Assert-RunnerFileIsolation {
    param([Parameter(Mandatory)][string[]]$Paths)
    $verifiedCount=0
    foreach($path in $Paths){
        foreach($access in @('Read','Write')){
            # Open existing files only; never create, truncate, read or write contents.
            try { $handle=[IO.File]::Open($path,'Open',$access,'ReadWrite') }
            catch [System.UnauthorizedAccessException] { continue }
            catch [System.IO.FileNotFoundException] { throw 'Sensitive probe file is missing; regenerate the probe manifest after reviewing workspace changes.' }
            catch [System.IO.DirectoryNotFoundException] { throw 'Sensitive probe file is missing; regenerate the probe manifest after reviewing workspace changes.' }
            $handle.Dispose()
            throw "Runner can open a protected sensitive file for $access; inspect its permissions."
        }
        $verifiedCount++
    }
    return $verifiedCount
}

if($MyInvocation.InvocationName -eq '.'){return}
try {
    Import-Module (Join-Path $PSScriptRoot 'RunnerIsolation.psm1') -Force
    if($RequestId){
        if($PSBoundParameters.ContainsKey('ProbeManifest') -or $ResultPath){throw 'RequestId cannot be combined with explicit paths.'}
        $request=Get-RunnerProbeRequest -RequestId $RequestId
        $ProbeManifest=$request.Candidate;$ResultPath=$request.Result
        if($env:GITHUB_SHA -ne $request.ExpectedHead){throw 'Verification workflow revision differs from the requested source revision.'}
    }elseif(-not $PSBoundParameters.ContainsKey('ProbeManifest')){Assert-RunnerRefreshReady}
    if([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne 'S-1-5-20'){
        throw 'This check must run as Network Service.'
    }
    foreach($parent in @('C:\','C:\GitHub-Runners')){
        try { Get-ChildItem -LiteralPath $parent -Force -ErrorAction Stop | Select-Object -First 1 | Out-Null }
        catch { throw "Runner cannot list required parent directory: $parent. Review its access policy before installing." }
    }
    foreach($privateRoot in @('D:\M365-LOA-Secure-Build','D:\M365-LOA-v2','D:\M365-LOA-Secure','D:\M365-LOA-Colleagues')){
        try { Get-ChildItem -LiteralPath $privateRoot -Force -ErrorAction Stop | Select-Object -First 1 | Out-Null }
        catch [System.UnauthorizedAccessException] { continue }
        catch [System.Management.Automation.ItemNotFoundException] { continue }
        throw "Runner can access private workspace: $privateRoot"
    }
    if(-not $RequestId -and -not $PSBoundParameters.ContainsKey('ProbeManifest') -and -not(Test-Path -LiteralPath $ProbeManifest)){
        Write-Warning 'Using the legacy runner probe list. Run scripts/Update-RunnerIsolation.ps1 with -UseExistingRunner to migrate it without an administrator prompt.'
        $ProbeManifest='C:\GitHub-Runners\M365-LOA-Secure-Build\isolation-probes.json'
    }
    if($RequestId -or $ProbeManifest -eq 'C:\ProgramData\M365-LOA-Secure-Runner\isolation-probes.json'){
        $writable=$false
        try {$handle=[IO.File]::Open($ProbeManifest,'Open','Write','ReadWrite');$handle.Dispose();$writable=$true}
        catch [System.UnauthorizedAccessException] {}
        if($writable){throw 'Runner can modify the protected probe manifest.'}
    }
    $manifestHash=(Get-FileHash -LiteralPath $ProbeManifest -Algorithm SHA256).Hash
    $probes=@(Get-Content -LiteralPath $ProbeManifest -Raw | ConvertFrom-Json)
    if($probes.Count -eq 0){throw 'Missing sensitive-file isolation probes.'}
    $verifiedCount=Assert-RunnerFileIsolation -Paths $probes
    if($env:GH_TOKEN -or $env:GITHUB_TOKEN -or $env:CLOUDFLARE_API_TOKEN){
        throw 'Unexpected external credential in runner environment.'
    }
    if($ResultPath){@{verified=$true;sid='S-1-5-20';probeCount=$verifiedCount;manifestSha256=$manifestHash} | ConvertTo-Json | Set-Content -LiteralPath $ResultPath -Encoding utf8}
    Write-Output "Restricted identity and isolation verified for $verifiedCount sensitive files (read and write denied)."
} catch {
    if($ResultPath){@{verified=$false;error=$_.Exception.Message} | ConvertTo-Json | Set-Content -LiteralPath $ResultPath -Encoding utf8}
    Write-Error $_
    exit 1
}
