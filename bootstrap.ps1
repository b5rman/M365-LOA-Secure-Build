# Developed entirely by Bruno Vijverman.
$ErrorActionPreference='Stop'
try {
    $reader=[IO.BinaryReader]::new([Console]::OpenStandardInput(),[Text.Encoding]::UTF8)
    $headerLength=$reader.ReadInt32()
    if($headerLength -lt 2 -or $headerLength -gt 1048576) {throw 'Invalid launch metadata length'}
    $headerBytes=$reader.ReadBytes($headerLength)
    if($headerBytes.Length -ne $headerLength){throw 'Incomplete launch metadata'}
    $launch=[Text.Encoding]::UTF8.GetString($headerBytes)|ConvertFrom-Json -AsHashtable
    $packageLength=$reader.ReadInt32()
    if($packageLength -lt 1 -or $packageLength -gt 134217728) {throw 'Invalid package length'}
    $packageBytes=$reader.ReadBytes($packageLength)
    if($packageBytes.Length -ne $packageLength){throw 'Incomplete audit package'}
    $reader.Dispose()
    $stream=[IO.MemoryStream]::new($packageBytes,$false)
    $archive=[IO.Compression.ZipArchive]::new($stream,[IO.Compression.ZipArchiveMode]::Read)
    $files=@{}
    try {
        foreach($entry in $archive.Entries){
            $entryStream=$entry.Open()
            $content=[IO.MemoryStream]::new()
            try {$entryStream.CopyTo($content);$files[$entry.FullName]=$content.ToArray()}
            finally {$entryStream.Dispose();$content.Dispose()}
        }
    } finally {$archive.Dispose();$stream.Dispose()}
    $packageBytes=$null
    . ([scriptblock]::Create([Text.Encoding]::UTF8.GetString($files['memory-loader.ps1']))) -Files $files -RuntimeRoot $launch.RuntimeRoot -ReviewVersion ([int]$launch.ReviewVersion)
    $global:LoaMemoryEntry=$launch.Entry
    if($launch.Entry -ceq 'Review'){
        $request=$launch.Review
        # Renderer warnings can contain private paths. Only print the typed outcome.
        $result=Invoke-LoaMemoryReview @request 2>$null 3>$null 4>$null 5>$null 6>$null
        if($result.ExitCode -isnot [int] -or $result.ExitCode -notin 0,1,2){throw 'Invalid review outcome.'}
        Write-Host ("Review {0}. Revision {1}. Confirmed {2}. Open {3}. Conflicts {4}." -f
            $result.Outcome,$result.Revision,$result.Confirmed,$result.Open,$result.Conflicts)
        if($result.ExitCode -eq 0 -and $request.Operation -eq 'Validate'){
            if($result.Outcome -in 'Reconcile','Restricted' -or $result.Conflicts){exit 2}
            if($result.Outcome -notin 'Validated','Unchanged'){throw 'Unexpected validation result.'}
        }
        if($result.ExitCode -eq 0 -and $result.Target){Write-Host $result.Target}
        if($result.ExitCode -eq 0 -and $request.Operation -eq 'Apply'){
            if($result.Outcome -eq 'Published'){Write-Host 'Check the three reports in the folder above before sharing.'}
            else {Write-Host 'No new reports were generated. Check the last published set or the originals.'}
        }
        exit $result.ExitCode
    }
    $entryBlock=Get-LoaMemoryScript $launch.Entry
    $bound=Convert-LoaMemoryArguments -Script $entryBlock -Arguments $launch.Arguments
    if ($launch.Entry -eq 'Invoke-M365LOA.ps1' -and @($entryBlock.Ast.ParamBlock.Parameters | Where-Object { $_.Name.VariablePath.UserPath -eq 'OutputProfile' }).Count) {
        if($bound.ContainsKey('ConsultantReviewRoot') -and (
            ($bound.ContainsKey('OutputProfile') -and $bound.OutputProfile -ne 'Secure') -or
            ($env:LOA_OUTPUT_PROFILE -and $env:LOA_OUTPUT_PROFILE -ne 'Secure'))){
            throw 'Consultant review requires the Secure output profile.'
        }
        $bound['OutputProfile']='Secure'
    }
    if($bound.ContainsKey('ConsultantReviewRoot')){Import-LoaMemoryReview}
    # Fail closed during package setup, then restore the normal fresh pwsh -File
    # error policy before running the unchanged audit. Modules read global scope.
    $ErrorActionPreference='Continue'
    $global:ErrorActionPreference='Continue'
    & $entryBlock @bound
    exit 0
} catch {
    if($launch.Entry -eq 'Review'){
        [Console]::Error.WriteLine('LOA: Review could not be completed. Check the package, ImportExcel and private run.')
        exit 1
    }
    [Console]::Error.WriteLine(('LOA: '+$_.Exception.Message))
    exit 1
}
