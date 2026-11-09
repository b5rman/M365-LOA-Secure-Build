#Requires -Version 7.2
[CmdletBinding()]
param(
    [string]$ProbeManifest='C:\GitHub-Runners\M365-LOA-Secure-Build\isolation-probes.json',
    [string]$ResultPath
)
$ErrorActionPreference='Stop'
function Assert-RunnerFileIsolation {
    param([Parameter(Mandatory)][string[]]$Paths)
    foreach($path in $Paths){
        try { $handle=[IO.File]::Open($path,'Open','Read','ReadWrite') }
        catch [System.UnauthorizedAccessException] { continue }
        catch [System.IO.FileNotFoundException] { continue }
        catch [System.IO.DirectoryNotFoundException] { continue }
        $handle.Dispose()
        throw 'Runner can open a protected sensitive file; inspect its permissions.'
    }
}
if($MyInvocation.InvocationName -eq '.'){return}
try {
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
    $probes=@(Get-Content -LiteralPath $ProbeManifest -Raw | ConvertFrom-Json)
    if($probes.Count -eq 0){throw 'Missing sensitive-file isolation probes.'}
    Assert-RunnerFileIsolation -Paths $probes
    if($env:GH_TOKEN -or $env:GITHUB_TOKEN -or $env:CLOUDFLARE_API_TOKEN){
        throw 'Unexpected external credential in runner environment.'
    }
    if($ResultPath){@{verified=$true;sid='S-1-5-20';probeCount=$probes.Count} | ConvertTo-Json | Set-Content -LiteralPath $ResultPath -Encoding utf8}
    Write-Output "Restricted identity and isolation verified for $($probes.Count) sensitive files."
} catch {
    if($ResultPath){@{verified=$false;error=$_.Exception.Message} | ConvertTo-Json | Set-Content -LiteralPath $ResultPath -Encoding utf8}
    Write-Error $_
    exit 1
}
