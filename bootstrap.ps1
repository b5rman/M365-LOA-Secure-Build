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
    . ([scriptblock]::Create([Text.Encoding]::UTF8.GetString($files['memory-loader.ps1']))) -Files $files -RuntimeRoot $launch.RuntimeRoot
    $global:LoaMemoryEntry=$launch.Entry
    $entryBlock=Get-LoaMemoryScript $launch.Entry
    $bound=Convert-LoaMemoryArguments -Script $entryBlock -Arguments $launch.Arguments
    if ($launch.Entry -eq 'Invoke-M365LOA.ps1' -and @($entryBlock.Ast.ParamBlock.Parameters | Where-Object { $_.Name.VariablePath.UserPath -eq 'OutputProfile' }).Count) {
        $bound['OutputProfile']='Secure'
    }
    # Fail closed during package setup, then restore the normal fresh pwsh -File
    # error policy before running the unchanged audit. Modules read global scope.
    $ErrorActionPreference='Continue'
    $global:ErrorActionPreference='Continue'
    & $entryBlock @bound
    exit 0
} catch {
    [Console]::Error.WriteLine(('LOA: '+$_.Exception.Message))
    exit 1
}
