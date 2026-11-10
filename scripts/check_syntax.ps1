#Requires -Version 7.2
$ErrorActionPreference = 'Stop'
$files = git ls-files
if ($LASTEXITCODE -ne 0) { throw 'Cannot enumerate tracked sources.' }
$count = 0
foreach ($name in $files) {
    if ([IO.Path]::GetExtension($name) -notin @('.ps1', '.psm1')) { continue }
    $tokens = $null
    $parseErrors = $null
    [void][Management.Automation.Language.Parser]::ParseFile((Join-Path (Get-Location) $name), [ref]$tokens, [ref]$parseErrors)
    if ($parseErrors.Count) {
        $parseErrors | ForEach-Object { Write-Output "$name`: $($_.Message)" }
        throw "PowerShell syntax check failed: $name"
    }
    $count++
}
Write-Output "PowerShell syntax passed: $count files."
