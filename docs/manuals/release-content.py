"""Maintained release explanations used by the consolidated manual."""

def release_sections(maintainer):
    start='### Find the tested commit and run the release'
    stop='### Release behavior and options'
    if maintainer.count(start)!=1 or maintainer.count(stop)!=1:
        raise ValueError('The maintainer walkthrough headings changed; update the guide renderer.')
    walkthrough=maintainer.split(start,1)[1].split(stop,1)[0].strip()
    sections=[
      ('prepare','Before you start','Prepare the tested source',r'''
Install **stable x64 PowerShell 7.7 or later** under `%ProgramFiles%\PowerShell` on the private Windows build machine. The release command checks the standard `7` folder first, then numbered side-by-side installation folders. It prints the selected executable and uses it for the build even if Build Manager was opened before the installation. Keep the private build tools unchanged while a release runs.

| Location | Purpose |
| --- | --- |
| `D:\M365-LOA-v2` | Main Git repository. Select a committed revision you have tested. |
| `D:\M365-LOA-Secure-Build` | Private release tooling and build dependencies. |
| `D:\M365-LOA-Secure-Build\releases\published` | Verified private base releases used by company packaging. |
| `D:\M365-LOA-Secure-Build\releases\runs` | Private source copies, build files, logs and test evidence. |

Update the main checkout through your normal development workflow, commit the intended changes, and test that commit. The release command does not pull updates or include uncommitted edits.

The build machine needs Git, Python 3.12 or newer with the existing build dependencies, .NET 10 and the native C++ toolchain, Node.js, and the PowerShell modules pinned by the selected source revision. The command checks prerequisites and reports missing dependencies.

**Keep this workspace private.** It contains source and build-time encryption material. Share the verified company ZIP produced by the packaging command.
'''),
      ('build','Build a release','Find the commit SHA and build',walkthrough),
      ('pipeline','What runs','What the command does',r'''
1. **Pin the revision.** Resolve the supplied commit or tag to one full SHA.
2. **Isolate the inputs.** Clone that revision into a new private run folder and capture the required build tools.
3. **Prepare the Secure edition.** Validate the source-owned runtime contract and export its declared files. The source owns the Secure console/report profile and memory loading support; exact older commits use their reviewed legacy adapter. Unsupported contracts or missing runtime files stop the run before packaging.
4. **Check the source and build.** Install the exact declared Node.js test dependencies inside the isolated source copy with lifecycle scripts disabled, run the full source suite, and compile a fresh native Windows EXE.
5. **Verify the result.** Run launcher and in-memory scenario tests, generate synthetic reports, compare workbook values/types/formulas, and check native integrity and version metadata.
6. **Create the private base release.** Stage the approved files, verify checksums and ZIP contents, then place the verified base release in its versioned publication folder. Use Company ZIP afterwards to prepare the file you send.

### Compatibility and source selection

The Build Manager shows Secure compatibility separately from GitHub test evidence. Refreshing preserves the selected commit; if it disappears, select another version explicitly. Adding unrelated developer tools or documentation does not change the runtime payload. A supported contract still requires all source and native checks to pass.

### Licence enforcement persists

New releases require `LOA-Licence.key` beside the EXE. The public endpoint and verification key are compiled into the native launcher. The private base release excludes licence keys; company packaging adds the company's key. The licence service must be reachable for the final release check. Use [Licence keys](#licences) to issue, revoke or reactivate keys. Older EXEs remain unchanged.

### Your console changes persist

The maintained adaptations keep the quieter output, meaningful stages, warnings and final paths. The generic heartbeat appears every **3 minutes**. Audit-log collection defaults to **90 minutes** and finishes earlier when its searches are complete. The operating guide documents `-AuditLogWaitMinutes` for an explicit limit. Redirected Unicode output is explicitly UTF-8.

### Allow the checks to finish

Expect several minutes for the source and in-memory suites; duration depends on the source revision and machine load. The console names each stage and prints its private log path. A new release requires fresh checks. Optional skips are checked against an explicit policy.

Audit verification uses offline and synthetic inputs. A separate live licence check verifies a signed response from the licence service without using a customer key. **No customer tenant audit is run.** The installed Secure and colleague editions remain in place.
'''),
      ('zip','Get the ZIP','Find and use the verified release',r'''
Successful completion prints **`Release ready:`**, followed by the ZIP path, and **`Evidence:`**, followed by the private run folder.

The output folder follows this pattern:

```text
D:\M365-LOA-Secure-Build\releases\published\
  M365-LOA-Secure-<version>-<UTC time>-<commit>-<run ID>\
    M365-LOA-Secure.zip
    M365-LOA-Secure\
    COMPLETE.json
```

This is the **private base release used by `New-CompanyPackage.ps1`**. The outer `COMPLETE.json` verifies its ZIP. Use the command above to create the company ZIP for delivery.

The base archive retains `LICENSE` and `RELEASE.json` for build verification and provenance, and contains no company key. Company packaging verifies those inputs, omits both files from the delivered ZIP, adds `LOA-Licence.key`, and recalculates `SHA256SUMS.txt`. Company and release metadata are saved in the private `RECEIPT.json` beside the finished company ZIP.

The seven delivered files are listed above under **What the company receives**. Customer configuration, certificates, audit output, negotiated pricing overrides, source snapshots and private test evidence are excluded.

### Installation is a separate step

Creating the release does not replace the installed EXE. Extract the finished company ZIP after any current audit has finished, preserving the customer's configuration and pricing separately. Keep the previous release ZIP for rollback.
'''),
      ('troubleshooting','If it stops','Read the failure before retrying',r'''
If the command returns an error, do not treat its candidate folder as a release. Use the failed stage's printed log path and the run's **`result.json`** to find the cause.

| Message or stage | Next action |
| --- | --- |
| Invalid or missing revision | Check the selected checkout and run `git rev-parse HEAD` again. Use the tested commit. |
| Missing dependency or module version | Install or restore the prerequisite named in the log, then retry. |
| Secure patch or source-layout conflict | Review the upstream change and update the maintained adaptation or dependency mapping. |
| Source, launcher or scenario test failure | Inspect the specific failure. Repair or investigate it before retrying; do not bypass the gate. |
| Workbook parity or integrity failure | Investigate the build or report difference before distributing anything. |
| Temporary Windows file-access error | Confirm the failing operation and that no relevant process still holds the file. Inspect the evidence before retrying. |

A retry creates a fresh run folder. Earlier successful releases remain available, and a failed run retains its private evidence.

**Never distribute `releases\runs`, `_archive`, or the whole build workspace.**
'''),
      ('reference','Reference','Options and workspace housekeeping',r'''
| Parameter | Meaning |
| --- | --- |
| `-SourceRef` | Required tested commit SHA or local tag/ref. There is no implicit revision. |
| `-SourceRepo` | Local source repository; defaults to `D:\M365-LOA-v2`. |
| `-Version` | Optional numeric release version; otherwise read from the selected commit's changelog. |
| `-ReleaseRoot` | Optional private output root; defaults to this workspace's `releases` folder. |

### Use an alternate release folder

Pass the same root to both commands:

```powershell
.\New-SecureRelease.ps1 -SourceRef '<tested-main-repo-commit>' -ReleaseRoot 'E:\LOA-Releases'
.\licence-service\New-CompanyPackage.ps1 -Company 'Example company' -ReleaseRoot 'E:\LOA-Releases'
```

Packaging selects the ZIP in the most recently modified publication folder beneath that root's `published` directory, then validates it. An invalid newest release stops packaging; it does not silently fall back to an older release. Add `-ReleaseZip '<full ZIP path>'` to select a particular release in that directory. Checksums, completion receipts and archive contents are still checked; external ZIPs and linked paths are rejected.

### Keep the workspace understandable

Use `New-SecureRelease.ps1` for new releases. It places generated files inside a unique run folder instead of filling the workspace root with new test folders.

The obsolete `_archive` directory was permanently deleted on 7 November 2026 at your request, removing 6,289 files (1.79 GiB). Its old artifacts are no longer recoverable from this workspace. Small historical move lists and verification records remain in `docs/cleanup/archive-deletion-20261107/`; these are records, not backups.

Current source, build dependencies, keys, published packages and successful release evidence remain in place. After deletion, all 51 lightweight tooling tests passed and live key administration was checked. Use `New-SecureRelease.ps1` for new builds so generated outputs stay inside their run folder.

Retired staging/delivery scripts, old manual render wrappers and generated native-test output were removed on 8 November 2026. Loose historical receipts now live in `docs/history/20261108-workspace`. The remaining root helpers are inputs to the release workflow; keep their paths unchanged. Dependency caches avoid downloading compiler packages again.

Back up the complete private build workspace. `MAINTAINER.md` contains the detailed architecture and maintenance notes. This HTML manual is private maintainer documentation and is not part of the customer ZIP.

### Refresh this manual after changing the instructions

```powershell
python 'D:\M365-LOA-Secure-Build\render-maintainer-guide.py'
```

This manual is generated from `MAINTAINER.md`, `licence-service/README.md` and `docs/manuals/release-content.py`. The old manual render wrappers were retired. The auditor guide is generated separately inside each isolated release build.


### Save future changes to GitHub

Repository: [M365-LOA-Secure-Build (private)](https://github.com/b5rman/M365-LOA-Secure-Build). These steps save the Secure tooling. Changes to the audit engine in `D:\M365-LOA-v2` must be committed in that separate repository.

#### 1. Start a change branch

Before starting new edits, check that `git status --short` is empty. If it lists earlier work, review and save that work first; do not discard it. Use a new descriptive branch name each time, for example `codex/update-maintainer-guide`.

```powershell
Set-Location 'D:\M365-LOA-Secure-Build'
git status --short
git switch main
if ($LASTEXITCODE -ne 0) { throw 'Cannot switch to main.' }
git pull --ff-only
if ($LASTEXITCODE -ne 0) { throw 'Pull failed; resolve it before continuing.' }
git switch -c codex/update-maintainer-guide
if ($LASTEXITCODE -ne 0) { throw 'Choose an unused branch name.' }
git config core.hooksPath .githooks
```

If you already made edits, review `git status` first and create your change branch from the current checkout before committing. Do not pull over unfinished work. If GitHub authentication fails, run `gh auth status` and, if required, `gh auth login` in your own PowerShell session; never paste a token into a source file.

#### 2. Edit and check the result

For manual changes, edit `docs/manuals/release-content.py` for shared release/reference instructions. Keep the generic `docs/templates/MAINTAINER.md` and `docs/templates/LICENCE-ADMIN.md` in sync with changes to their local counterparts, `MAINTAINER.md` and `licence-service/README.md`. Keep account identifiers, company details and keys out of the generic templates. Regenerate and open the HTML:

```powershell
python render-maintainer-guide.py
if ($LASTEXITCODE -ne 0) { throw 'Manual generation failed.' }
Start-Process '.\MAINTAINER-GUIDE.html'
```

For code changes, use the same local command that GitHub runs. Running the command by hand uses your installed PowerShell, Python, Node.js, Git and .NET. The dedicated self-hosted runner is used only for automatic GitHub jobs. Review and stage any new source files first so the runner can include them; ordinary edits to tracked files are picked up automatically.

```powershell
.\Invoke-Checks.ps1
```

The command tests a temporary source-only copy and leaves the operational files alone. Its ten stages check source syntax, the publication guard, release/service/packaging behavior, compilation of the real launcher with synthetic resources, native licence validation using temporary test keys, and generic manual generation. It stops at the first failure. The final status and individual logs are in `checks\runs\<timestamp>\summary.json` and the adjacent `.log` files. Fix any failed stage and rerun the command.

GitHub runs this same command on your dedicated self-hosted Windows runner for your own pull requests originating from this repository. Forks and other actors are skipped. The PC must be awake and online; jobs queue while it is offline. The Windows service can run without you being signed in. A local run is optional before pushing; it helps catch errors earlier. There is no extra automatic run after merging. Do not merge until **Secure checks** passes and you have reviewed any Cubic findings. The current GitHub plan does not enforce required checks for this private repository; GitHub Pro would be needed to enforce that rule. No subscription change is part of this setup.

The runner is installed separately at `C:\GitHub-Runners\M365-LOA-Secure-Build`; its label is `loa-secure-build`. It runs as **Network Service** through a Windows service, with explicit access denied to the main audit and private build/customer installation folders. Each GitHub job verifies this identity and isolation before testing. The workflow's owner filter is an extra precaution; it cannot replace account isolation because PRs can modify workflow code.

The service starts with Windows and does not require you to stay signed in. Check its status in GitHub **Settings > Actions > Runners** or Windows **Services**. For first-time restricted service setup when the runner is idle, open **PowerShell 7 as Administrator** under your GitHub-authenticated maintainer account and run:

```powershell
& 'D:\M365-LOA-Secure-Build\scripts\Install-RunnerService.ps1'
```

This is a one-time provisioning command and records a marker outside the job-writable runner folder. It refuses attempts after granting service access and checks the runner root permissions even if its local marker is missing. A failed pre-grant attempt can resume only while the marker confirms no service access was granted, no service exists, and the runner ACL still grants access only to the maintainer, Administrators and SYSTEM. For recovery, use fresh verified runner binaries and dependencies; never execute previously job-writable tools as Administrator or bypass the marker. It expects the official runner package already installed in the separate runner directory. It prepares service-specific dependencies and access permissions, then uses a temporary Network Service task to verify that the private folders and every recorded sensitive file are inaccessible before registering the runner service. If Windows refuses an ACL update, provisioning continues only if the actual service-account access check still denies that file. Any readable or writable file, missing probe file, or unexpected error stops installation. The temporary verification task is removed automatically. After verification it registers the service, waits for it to remain running and report online to GitHub, and removes the old sign-in shortcut. Its result and diagnostics are stored there as `service-install-result.json` and `service-install.log`. The `_work` folder contains disposable job checkouts and `_diag` contains runner diagnostics. Keep customer data out of that folder and never commit runner registration credentials. Starting/stopping the service requires administrator rights; let jobs finish before maintenance.

The workflow uses your PC's compute, uploads no artifacts or caches, and has no GitHub-hosted fallback. GitHub currently lists self-hosted execution as free. [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).




### Refresh remotely without a Windows administrator prompt

With the existing Secure runner online and idle, use an ordinary PowerShell 7 window under your maintainer account:

```powershell
& 'D:\M365-LOA-Secure-Build\scripts\Update-RunnerIsolation.ps1' -UseExistingRunner
```

Keep the runner service running for this option. GitHub CLI must be signed in as the repository owner. Commit and push the reviewed source first; the command checks that the local branch matches GitHub. It creates a protected local candidate list, then asks the existing Network Service runner to verify read/write denial. Only a random request ID goes to GitHub; file paths and contents remain local. A successful result must match the candidate hash, file count and service identity before the list replaces the previous manifest.

An incomplete or failed refresh leaves the old list intact and blocks normal checks with an incomplete-refresh message. Inspect the manual verification job in GitHub Actions and retry this same command after correcting the reported problem. The next attempt uses a new request ID. Do not remove the pending marker or edit the file list by hand. If the runner is offline or busy, the command stops before starting a refresh; retry when it is available. This option does not create a scheduled task, reinstall the service or change private-file permissions.

The administrator method below remains available for first installation or maintenance when the existing runner cannot be used. A pending existing-runner refresh must be completed through the same option before switching methods.

### Refresh runner isolation after workspace changes

After creating or removing releases, company packages, keys or sensitive audit files, open **PowerShell 7 as Administrator** and run:

```powershell
$ErrorActionPreference = 'Stop'
Stop-Service -Name 'actions.runner.b5rman-M365-LOA-Secure-Build.DESKTOP-LOA-Secure'
& 'D:\M365-LOA-Secure-Build\scripts\Update-RunnerIsolation.ps1'
```

Wait for active jobs to finish before stopping this dedicated runner. Keep it stopped if the refresh fails. Restart it only after the command confirms a successful refresh:

```powershell
Start-Service -Name 'actions.runner.b5rman-M365-LOA-Secure-Build.DESKTOP-LOA-Secure'
```

The refresh discovers the current sensitive files, rejects links except dependency-directory aliases (`node_modules`) within the same protected root, and uses a temporary Network Service task to verify that each file cannot be opened for reading or writing. It does not read file contents or loosen workspace permissions. Only a successful verification replaces `C:\ProgramData\M365-LOA-Secure-Runner\isolation-probes.json`; a failed refresh preserves the previous list. That directory permits the runner to read the list but not change it. The task and temporary files are removed afterwards.

If a refresh fails, keep the runner stopped until a refresh succeeds; then restart it with the command above. Inspect the reported permissions or linked path before retrying. Do not rerun the installation command, edit the probe list by hand, or relax the deny rules. Existing installations temporarily use the old list until the first successful refresh; the GitHub job prints a migration warning in that case. New installations use the protected list immediately. Successful refresh records that migration is complete; if the protected manifest is later missing, checks fail instead of returning to the old list.

Release-affecting changes also need the full release command and its native/source/report checks before distributing a new EXE. This local check command does not deploy Cloudflare or run customer audits.

#### 3. Stage only the intended source files

Review `git diff`, then name the files you changed. This example stages the shared instructions; replace the path with your own reviewed source paths. Generated `MAINTAINER-GUIDE.html` and local customized manuals are intentionally ignored. Their generic sources are what GitHub preserves.

```powershell
git diff --stat
git diff
git add -- docs/manuals/release-content.py
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
git diff --cached --name-only
git diff --cached
python scripts/check_repository.py --self-test
if ($LASTEXITCODE -ne 0) { throw 'Guard self-tests failed.' }
python scripts/check_repository.py
if ($LASTEXITCODE -ne 0) { throw 'Publication guard failed; do not commit.' }
```

A genuinely new source file needs an entry in `repository-files.json` and a matching allow rule in `.gitignore`; stage those changes together. Never use `git add -f` to bypass a private-file exclusion. If a private file was accidentally staged, use `git restore --staged -- 'path-to-file'`; it keeps the file on disk. The guard helps catch mistakes, but you must still review the staged content. Do not put keys, customer files, receipts, SQL backups or real configuration in Git, even in this private repository.

#### 4. Commit and push your branch

Replace the example commit message with a short description of your change. The pre-commit hook runs the publication guard again.

```powershell
git commit -m 'Update maintainer instructions'
if ($LASTEXITCODE -ne 0) { throw 'Commit failed; nothing to push yet.' }
git push -u origin HEAD
if ($LASTEXITCODE -ne 0) { throw 'Push failed; changes are only saved locally.' }
git status -sb
```

A **commit** saves a local revision. A successful **push** copies it to GitHub. The branch still needs to be merged into `main` before a normal new checkout includes the change.

#### 5. Merge the reviewed change into main

Open the repository on GitHub, select **Compare & pull request** for your branch, review **Files changed**, create the pull request and merge it after the relevant checks pass. Then update your local main branch:

```powershell
git switch main
if ($LASTEXITCODE -ne 0) { throw 'Cannot switch to main.' }
git pull --ff-only
if ($LASTEXITCODE -ne 0) { throw 'Main did not update; inspect the error.' }
git log -1 --oneline
git status -sb
```

Confirm GitHub shows the change on `main` and Git reports no uncommitted changes or commits ahead of `origin/main`. Pushing this repository does not deploy Cloudflare, rebuild an EXE or change any company's key.

### Back up the private files separately

GitHub deliberately excludes operational files. Make a private backup after issuing or deleting a key, changing its status/expiry, creating a company package, changing configuration, and before cleanup or a machine migration. Keep dated versions on encrypted storage outside this workspace and keep another protected copy on a separate device or backup service. A normal ZIP is not encrypted.

| Item | Why keep it? |
| --- | --- |
| `licence-service\private\` (entire folder) | Original licence key files, issue records, company ZIPs and receipts. The database stores hashes and cannot recreate the original key values. |
| `licence-service\client-config.json` | Existing endpoint and public verification key used by production builds. |
| `licence-service\wrangler.jsonc` | Correct Cloudflare account, database and Worker configuration. |
| `MAINTAINER.md`, `licence-service\README.md`, `MAINTAINER-GUIDE.html` | Your customized local instructions, including operational details omitted from GitHub. |
| `releases\published\` | Verified base ZIPs, their adjacent files and `COMPLETE.json` receipts needed for packaging and rollback. Preserve the directory structure. |
| Cloudflare D1 export | Live licence statuses, expiries and administration/deletion history. A folder copy does not back up the online database. |
| Optional: successful `releases\runs\` folders | Build logs and detailed verification evidence. Large caches can be downloaded again. |

Customer connection files, certificates and reports in other installation folders are outside this backup selection. Back those up separately if you need to retain them. GitHub account recovery and Cloudflare account recovery/MFA codes belong in your password manager or another protected recovery store.

#### Create a dated private backup

Use PowerShell 7. First connect an **encrypted external drive** and create a private backup destination, for example `E:\LOA-Backups`. Change `$backupRoot` below to that existing destination. It must be outside the build workspace. The command copies private files without changing the originals, exports the live D1 database, verifies copied file hashes and writes a checksum manifest. It does not encrypt the destination for you.

Close build/packaging tasks and avoid key administration while the backup runs, so the copied files and database export describe the same maintenance point. Run the whole block together. If it fails, retain the last successful backup; the new folder is incomplete until `BACKUP-COMPLETE.txt` exists.

```powershell
$ErrorActionPreference = 'Stop'
$workspace = 'D:\M365-LOA-Secure-Build'
$backupRoot = 'E:\LOA-Backups' # Change to your encrypted backup destination.
if (-not (Test-Path -LiteralPath $backupRoot -PathType Container)) {
    throw 'Connect the encrypted drive and create the backup root first.'
}
$backupRoot = (Resolve-Path -LiteralPath $backupRoot).Path
$workspacePrefix = [IO.Path]::GetFullPath($workspace).TrimEnd('\') + '\'
if (($backupRoot.TrimEnd('\') + '\').StartsWith($workspacePrefix, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Choose a backup destination outside the workspace.'
}
$backupFolder = Join-Path $backupRoot ('LOA-private-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $backupFolder -ErrorAction Stop | Out-Null
$items = @(
    'licence-service\private',
    'licence-service\client-config.json',
    'licence-service\wrangler.jsonc',
    'MAINTAINER.md',
    'licence-service\README.md',
    'MAINTAINER-GUIDE.html',
    'releases\published'
)
foreach ($relative in $items) {
    $source = Join-Path $workspace $relative
    $target = Join-Path $backupFolder $relative
    if (-not (Test-Path -LiteralPath $source)) { throw "Missing backup input: $relative" }
    New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
    Copy-Item -LiteralPath $source -Destination $target -Recurse -Force
    $sourceItem = Get-Item -LiteralPath $source
    $files = if ($sourceItem.PSIsContainer) {
        Get-ChildItem -LiteralPath $source -File -Recurse -Force
    } else { $sourceItem }
    foreach ($file in $files) {
        $relativeFile = [IO.Path]::GetRelativePath($workspace, $file.FullName)
        $copy = Join-Path $backupFolder $relativeFile
        if ((Get-FileHash -LiteralPath $file.FullName).Hash -ne (Get-FileHash -LiteralPath $copy).Hash) {
            throw "Copy verification failed: $relativeFile"
        }
    }
}
Push-Location (Join-Path $workspace 'licence-service')
try {
    npx wrangler d1 export loa-licences --remote --output (Join-Path $backupFolder 'loa-licences.sql')
    if ($LASTEXITCODE -ne 0) { throw 'Database export failed; backup is incomplete.' }
} finally { Pop-Location }
if ((Get-Item -LiteralPath (Join-Path $backupFolder 'loa-licences.sql')).Length -eq 0) {
    throw 'The database export is empty.'
}
$manifest = @(Get-ChildItem -LiteralPath $backupFolder -File -Recurse -Force | ForEach-Object {
    [pscustomobject]@{
        Path = [IO.Path]::GetRelativePath($backupFolder, $_.FullName)
        SHA256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
    }
})
$manifest | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $backupFolder 'BACKUP-SHA256.json') -Encoding utf8
'Local files copied and verified; D1 exported. Worker SIGNING_JWK is NOT included.' |
    Set-Content -LiteralPath (Join-Path $backupFolder 'BACKUP-COMPLETE.txt') -Encoding utf8
Write-Output "Private backup completed: $backupFolder"
```

If Cloudflare rejects the export, use the [Cloudflare troubleshooting checklist](#service), then rerun the backup into a new dated folder. Export is a read operation, but Cloudflare notes that database requests may be queued during an export; choose a quiet time. [Cloudflare D1 import/export documentation](https://developers.cloudflare.com/d1/best-practices/import-export-data/).

#### Verify a saved backup

Replace the folder below with the dated backup you just made. This checks the saved checksum list without printing file contents. Periodically test restoration to a separate folder as well; matching hashes do not prove a complete service recovery.

```powershell
$ErrorActionPreference = 'Stop'
$backupFolder = 'E:\LOA-Backups\LOA-private-YYYYMMDD-HHMMSS'
if (-not (Test-Path -LiteralPath (Join-Path $backupFolder 'BACKUP-COMPLETE.txt'))) {
    throw 'This backup did not finish.'
}
$manifest = Get-Content -LiteralPath (Join-Path $backupFolder 'BACKUP-SHA256.json') -Raw | ConvertFrom-Json
foreach ($entry in $manifest) {
    $file = Join-Path $backupFolder $entry.Path
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $entry.SHA256) {
        throw "Backup verification failed: $($entry.Path)"
    }
}
Write-Output "Verified $(@($manifest).Count) backup files."
```

#### Restore after replacing the build machine

1. Verify the selected backup, then clone this private repository and install the prerequisites listed in its root `README.md`. Restore the main audit repository separately.
2. Copy the saved workspace files back to the same relative paths in the new `D:\M365-LOA-Secure-Build` checkout. Use your actual `client-config.json` and `wrangler.jsonc`, not the example files. Restrict access to the restored private folder to your Windows account; copied files inherit destination permissions.
3. Run `scripts\Initialize-Workspace.ps1` only to create any missing local manual files, enable the hook with `git config core.hooksPath .githooks`, and regenerate the HTML with `python render-maintainer-guide.py`.
4. Sign in to GitHub and Wrangler again. If the existing Cloudflare service/database still exists, keep using it; replacing the PC does not require importing the SQL backup or redeploying the service.
5. Run `Manage-LoaLicence.ps1 -Action List` from the `licence-service` folder and check a known company's EXE with `--licence-check`. Confirm the known licence IDs and current statuses before creating a new package.
6. If the database itself was lost, restore the SQL into a separate, empty recovery database first and validate it before changing the production binding. Do not import an old dump over the live database: it can conflict with current records and reinstate old status/expiry values. Reconcile revocations and deletions made after the backup. Follow the Cloudflare import documentation linked above.

#### Recovery limit: the Worker signing secret

The existing `SIGNING_JWK` was uploaded directly to Cloudflare without retaining a local private-key copy. **It is not in GitHub, these local backups or the D1 SQL export.** Cloudflare does not provide the stored secret value through its normal dashboard or Wrangler management commands. See [Cloudflare Worker secrets](https://developers.cloudflare.com/workers/configuration/secrets/).

Keep the existing Worker and its signing secret intact during a PC restore. Do not rerun `setup-signing.mjs` to fix authentication or recovery: a new signing key would not match the public key embedded in existing EXEs. If the Worker secret is lost and no separate original signing-key backup exists, recovery requires a planned key transition and replacement EXEs. This backup procedure protects the local files and database; it does not by itself provide full recovery from loss of the Cloudflare signing secret.

''')]
    return sections
