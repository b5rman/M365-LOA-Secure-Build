#Requires -Version 7.2
$ErrorActionPreference='Stop'
$workspaceRoot=Split-Path -Parent $PSScriptRoot
$copies=@(
 @('docs/templates/MAINTAINER.md','MAINTAINER.md'),
 @('docs/templates/LICENCE-ADMIN.md','licence-service/README.md'),
 @('licence-service/wrangler.example.jsonc','licence-service/wrangler.jsonc')
)
foreach($pair in $copies){$target=Join-Path $workspaceRoot $pair[1];if(-not(Test-Path -LiteralPath $target)){Copy-Item -LiteralPath (Join-Path $workspaceRoot $pair[0]) -Destination $target;Write-Output ('Created '+$pair[1])}}
Write-Output 'Existing local files were preserved. Configure wrangler.jsonc and restore client-config.json from your secure backup before production builds. Do not rotate signing keys during recovery.'
