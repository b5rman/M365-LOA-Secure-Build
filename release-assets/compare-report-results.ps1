# Developed entirely by Bruno Vijverman.
$ErrorActionPreference='Stop'
Import-Module ImportExcel -RequiredVersion 7.8.10 -ErrorAction Stop
$baselineLog=Get-Content "$PSScriptRoot/file-based-report.log" -Raw
$baselineJson=[regex]::Match($baselineLog,'(?s)\{\s*"ParsedPowerShellFiles".*?\r?\n\}').Value|ConvertFrom-Json
if(-not $baselineJson.EvidenceFolder){throw 'Missing fresh baseline report evidence'}
function Find-DefaultWorkbook([string]$Root) {
    $matches=@(foreach($file in Get-ChildItem $Root -Recurse -Filter 'M365_LicenseAssessment_*.xlsx') {
        if($file.Directory.Name -eq 'deliverables' -and @(Get-ChildItem $file.Directory.FullName -File).Count -eq 3){$file.FullName}
    })
    if($matches.Count -ne 1){throw "Expected one default workbook in $Root"}
    return $matches[0]
}
$baseline=Find-DefaultWorkbook $baselineJson.EvidenceFolder
$native=Find-DefaultWorkbook "$PSScriptRoot/native-report-evidence"
$before=Open-ExcelPackage -Path $baseline
$after=Open-ExcelPackage -Path $native
try {
    $left=@($before.Workbook.Worksheets); $right=@($after.Workbook.Worksheets)
    if(($left.Name -join '|') -cne ($right.Name -join '|')){throw 'Workbook sheet order/names changed'}
    $cells=0
    for($i=0;$i -lt $left.Count;$i++) {
        $a=$left[$i];$b=$right[$i]
        if([string]$a.Dimension.Address -cne [string]$b.Dimension.Address){throw "Worksheet dimensions changed: $($a.Name)"}
        if($null -eq $a.Dimension){continue}
        for($row=$a.Dimension.Start.Row;$row -le $a.Dimension.End.Row;$row++) {
            for($col=$a.Dimension.Start.Column;$col -le $a.Dimension.End.Column;$col++) {
                $x=$a.Cells[$row,$col];$y=$b.Cells[$row,$col]
                $xType=if($null -eq $x.Value){''}else{$x.Value.GetType().FullName}
                $yType=if($null -eq $y.Value){''}else{$y.Value.GetType().FullName}
                if($xType -cne $yType -or -not [object]::Equals($x.Value,$y.Value) -or $x.Formula -cne $y.Formula){throw "Workbook value/type/formula differs: $($a.Name)!$($x.Address)"}
                $cells++
            }
        }
    }
    [pscustomobject]@{CustomerWorkbookSheetsCompared=$left.Count;CellsCompared=$cells;IdenticalCellValues=$true;IdenticalFormulas=$true;ExcludedVolatileFields=@();LiveTenantCalled=$false}|ConvertTo-Json|Set-Content "$PSScriptRoot/report-parity.json"
} finally { $before.Dispose();$after.Dispose() }
Get-Content "$PSScriptRoot/report-parity.json"
