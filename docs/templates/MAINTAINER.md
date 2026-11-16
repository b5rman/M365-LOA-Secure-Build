# M365 LOA Secure — private build

Developed entirely by Bruno Vijverman.

## Workspace location and backup

The private Secure build workspace is `D:\M365-LOA-Secure-Build`. Back up this complete folder for future Secure-edition changes and rebuilds. Use the company-packaging command to create the ZIP you send; installed copies are separate from the build workspace.

The workspace was relocated on 6 November 2026 after every file was checked by SHA-256. `docs/history/20261108-workspace/relocation-verification.json` records the original location, the verified file manifest and the small documentation/metadata updates made after the move. Historical logs and test evidence retain the paths at which those checks originally ran.

The retired one-time `bootstrap_workspace.py` setup script was removed with the obsolete archives. It is not needed for rebuilding. The normal build uses the maintained release tools and source inputs in this workspace.

Do not distribute this directory. It contains the source snapshot, build-time encryption keys, compiler files and synthetic test evidence. Distribute only the company ZIP announced by `licence-service/New-CompanyPackage.ps1`.

The original repository, D:\M365-LOA-Colleagues and its ZIP remain untouched. Historical original/distribution hashes are retained under `docs/history/20261108-workspace/`. runtime-source is the pinned private snapshot; prepare-memory.py verifies its hashes and creates loading-only adaptations in memory-source. Assessment logic, pricing and recommendation wording remain unchanged.

## Workspace cleanup and retained records

On 7 November 2026, the two obsolete cleanup archives under `_archive` were permanently deleted at the owner's request. This removed 6,289 files (1.79 GiB). The archived test builds, failed release attempts and retired setup files can no longer be restored from this workspace.

Small historical move lists and verification receipts remain under `docs/cleanup/archive-deletion-20261107/`. They are records of the cleanup, not backups. All 269 protected working files matched their pre-deletion hashes. The 51 release, service and packaging tests passed after deletion, and the live List command confirmed that key administration still works.

Active source snapshots, release tools, compiler/package dependencies, successful release evidence, published ZIPs, company packages and private key files remain in place. Use `New-SecureRelease.ps1` for normal updates; it creates fresh generated outputs inside isolated `releases/runs/<run ID>/` folders. The retired snapshot staging/delivery workflow was removed on 8 November 2026; use the current isolated release command.

## Architecture

The native AOT launcher authenticates/decrypts the embedded ZIP into memory. Only four allowlisted data files are extracted into a unique private runtime directory under %LOCALAPPDATA%\M365-LOA-Secure\Runtime. Operator connection/engagement configuration and optional pricing overrides are handled as in the existing edition. No proprietary .ps1/.psm1/.psd1 file is extracted, including the loader and entry point.

The installed PowerShell 7 process receives length-framed metadata and the decrypted ZIP through an inherited anonymous standard-input pipe. Only the generic bootstrap is on the process command line, encoded for reliable Unicode transport. It is not a secret and the encoding is not encryption. It never includes the payload or key. The authenticated loader creates shared classes before dependent scriptblocks, imports each module into its own module scope, and obtains scenarios/postprocessors from the memory package. Source-path references are adapted to virtual roots for reference-data lookup.

PowerShell logging, AMSI, execution controls and endpoint security are not disabled. In-memory source is still recoverable by someone with sufficient access; script-block logging, paging and crash dumps can retain it. This change removes plaintext temporary-script extraction; it is not a guarantee against reverse engineering or a guarantee that Windows never writes process memory to disk.

The readable app-registration script remains public. Microsoft-installed PowerShell modules are not bundled or changed; external modules may maintain their own normal caches/temporary files. Runtime folders are removed after the child exits. Double-click console retention and three-minute liveness messages are preserved. Ctrl+C remains handled by the console processes.

## Rebuild and verify

Use `New-SecureRelease.ps1 -SourceRef <tested commit SHA>` for every new production release. The full walkthrough follows below. It builds in an isolated run directory and performs the required verification; the former snapshot staging/delivery scripts are retired.

The root-level Python and PowerShell helpers are maintained inputs to that command. Keep them at their existing paths. Compiler caches, `test-deps`, `runtime-source`, `release-assets`, `launcher` and `cancel-check` are working dependencies, not leftover test folders. `snapshot-baseline.json` remains required by the source-adaptation tooling.

The EXE remains unsigned until a dedicated signing certificate/service is configured. Do not use a customer's audit certificate for software signing.

## Workspace layout after final cleanup

- `MAINTAINER-GUIDE.html`: the manual to open.
- `New-SecureRelease.ps1`: build a new verified base release.
- `licence-service`: package a company ZIP and administer its keys.
- `releases`: published base releases and successful-build evidence.
- `docs/history/20261108-workspace`: historical receipts moved out of the working folders.
- `docs/cleanup`: cleanup records; these are not backups of deleted files.

On 8 November 2026, 43 files belonging to 16 retired/generated items were removed and 11 historical records were organized under docs/history. Current build helpers, dependency caches, source snapshots, company ZIPs and all key files were preserved. The old HTML renderer wrappers were removed; refresh the manual with `python render-maintainer-guide.py`. Remaining working files should stay at their current paths.

## Create a new Secure release with one command

Open [MAINTAINER-GUIDE.html](MAINTAINER-GUIDE.html) for the offline HTML walkthrough with copy buttons, step navigation, themes and print support. Refresh it after editing these instructions with `python 'D:\M365-LOA-Secure-Build\render-maintainer-guide.py'`.

### Find the tested commit and run the release

Use PowerShell 7 on the private Windows build machine. These commands can be run from any working directory.

1. Update the checkout in `D:\M365-LOA-v2`, commit the changes intended for release, and test that committed revision. Use the same checkout for the steps below; if you switch commits or pull more changes afterward, test the newly selected revision before releasing it.

2. Check for uncommitted changes:

   ```powershell
   git -C 'D:\M365-LOA-v2' status --short
   ```

   No output means the working tree is clean. If files are listed, review them: changes intended for the release must be committed and tested. Uncommitted edits and untracked files are excluded from the release. Do not commit customer files or unrelated local files merely to make this check clean.

3. Find the full SHA of the currently checked-out commit:

   ```powershell
   git -C 'D:\M365-LOA-v2' rev-parse HEAD
   ```

   Copy the full value printed by Git. `HEAD` identifies the current commit; it does not prove that the commit has passed testing.

4. Run the release command, replacing the placeholder with that tested commit SHA:

   ```powershell
   & 'D:\M365-LOA-Secure-Build\New-SecureRelease.ps1' -SourceRef '<paste the tested commit SHA here>'
   ```

   Wait for the command to finish successfully and print `Release ready:` with the ZIP path. If it fails, inspect the indicated log before retrying. Installation or distribution of the ZIP is a separate step.

Alternatively, after completing the checkout review and testing above, capture the SHA and pass it directly without copying it manually:

```powershell
$releaseCommit = git -C 'D:\M365-LOA-v2' rev-parse --verify HEAD
if ($LASTEXITCODE -ne 0) { throw 'Could not determine the source commit. Release not started.' }

Write-Host "Building tested commit: $releaseCommit"
& 'D:\M365-LOA-Secure-Build\New-SecureRelease.ps1' -SourceRef $releaseCommit
```

Both approaches pin the same committed source revision. The release command performs its own fresh verification before publishing the ZIP.

### Release behavior and options

Use PowerShell 7 on the private Windows build machine:

```powershell
& 'D:\M365-LOA-Secure-Build\New-SecureRelease.ps1' -SourceRef '<tested commit SHA or local tag>'
```

The command resolves the reference once, clones that exact commit into a fresh private run folder, checks the selected source runtime contract, runs its full offline suite, exports the declared runtime, builds the native EXE, runs the in-memory scenario and launcher checks, generates synthetic reports, compares workbook cell values/types/formulas and verifies the final executable and ZIP.

`-SourceRepo` defaults to `D:\M365-LOA-v2`. `-Version` overrides the selected commit's numeric current version from CHANGELOG.md. `-ReleaseRoot` defaults to this workspace's `releases` directory. There is no implicit source revision, pull, skip-verification option or automatic system-wide installation.

Successful output is under `releases/published/M365-LOA-Secure-<version>-<UTC time>-<commit>-<run ID>/`. This is the private, key-free base release for `licence-service/New-CompanyPackage.ps1`. It retains LICENSE and RELEASE.json as build records. Run company packaging to create the customer ZIP: it omits those two files, includes LOA-Licence.key, and recalculates checksums. The seven delivered files are the EXE, key, README.md, INSTRUCTIONS.html, setup script, standard pricing CSV and SHA256SUMS.txt. Company and release metadata stay in the private RECEIPT.json beside the company ZIP. Send only the resulting company ZIP.

Private source snapshots, encryption material and full logs remain under `releases/runs/<run ID>/`. Never distribute that folder or the whole build workspace. Each step prints its log path. A failure returns nonzero; inspect `result.json` and the failed step's log before retrying. A retry creates a new run; old successful releases remain available. Candidate folders from failed runs are not releases.

The currently installed Secure edition, customer audit packages, connection files, certificates, output and negotiated pricing are not copied into the new package or modified. Installation is a separate step after any running audit has finished. Retain the previous release ZIP for rollback.

The command uses Git, Python 3.12 or newer with cryptography/markdown-it-py/psutil, .NET 10 and the native Windows C++ toolchain, Node.js for report-script checks, and the PowerShell modules pinned by the selected main commit. It checks prerequisites and reports missing modules; it does not install system-wide dependencies. The build installs the exact source-declared `docx` test dependency inside its own isolated source checkout with npm lifecycle scripts disabled, verifies that it loads, and runs the Node report tests. It does not modify the main checkout or a shared node_modules folder. Native compilation may use NuGet. All audit verification uses offline/synthetic inputs and does not connect to a tenant. Intentional optional Word/Node document tests and the host-dependent symbolic-link test are recorded by exact suite/name policy in private reviewed-skips.json; arbitrary skipped tests block release.

New LOA versions carry `packaging/loa-runtime-contract.json` and a source-owned runtime exporter. The contract declares the runtime files, test-module versions and supported Standard/Secure behavior. Adding unrelated documentation or developer tools does not change the payload. The Secure profile retains the 90-minute audit-log default and the concise console messages; the launcher retains its three-minute progress message.

The Build Manager shows **Secure compatibility separately from test evidence**. Refreshing keeps the selected source commit. If that commit disappears from the list, selection clears with an explanation; it does not silently choose an older release. Package creation checks compatibility again before contacting the key service. A compatible contract still has to pass the full source, native and report checks before publication.

An unsupported contract or missing runtime dependency stops early with the reason. Update and test the LOA/Secure tooling together; do not bypass validation. Existing v0.9.233 and v0.9.235 source revisions listed in `release-assets/legacy-contracts.json` use the frozen legacy adapter. Unknown contract-free revisions are not automatically patched.

Release maintenance code is in New-SecureRelease.ps1, secure_release.py and release_support.py. Run its fast behavioral suite with `python -m unittest test_secure_release -v` from this build folder. A real end-to-end command invocation is also required when changing build orchestration or verification behavior. Signing and distribution IDs remain outside this command.

`release-assets/source-layout.json` belongs to the frozen legacy adapter only. Contract-bearing LOA releases declare their module and scenario file inventories in the main repository's runtime manifest; add or remove entries there with the corresponding source changes. Unrelated tools and documentation are ignored. Missing or undeclared runtime files stop compatibility checks before packaging.

Keep the private maintainer tooling unchanged while a release command runs. Concurrent release runs use separate build/output folders, but editing the tool files during input capture can make the recorded tool hash differ from the captured tool snapshot. Hashing the captured bytes directly is a deferred provenance improvement.

Validated release: 0.9.233 from commit bc5b2980f915bbcaacc491a960941e8610e2f958, run 20261107T090845Z-bc5b2980f915-2749c454. Source tests: 14,466 passed, 94 explicitly reviewed optional skips, zero failures. Launcher tests: 20; in-memory scenario tests: 4,787; workbook parity: five sheets. The maintained adaptation also forces UTF-8 for redirected launcher/PowerShell output; the fresh-console Unicode regression protects accented and non-Latin text. Delivery verification confirms all 223 original source files, main Git status and 16 protected installed files/archives unchanged. See the run's delivery-verification.json.

A development attempt encountered the upstream catalogue-restore test's documented transient Windows file-access race. The command stopped; three focused reruns and a fresh complete invocation passed without changing the selected source or bypassing checks. For any future failed source test, inspect its evidence before retrying; do not package a failed run.


## Online licence service

New isolated Secure releases require a separately issued `LOA-Licence.key` beside the EXE. Each audit/probe checks the hosted service before starting. Existing installed editions and old ZIPs are unchanged. A service or internet outage blocks new audits; running audits and saved reports are unaffected.

Open [the Licence keys section](MAINTAINER-GUIDE.html#licences) for issue/revoke/reactivate commands and deployment details.

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action List
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action Issue -Name 'Company name'
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action Revoke -LicenceId '<licence UUID>'
```

The service project and key files are private build-machine material. The release command captures the public service endpoint/key and native verifier from `licence-service`, then runs missing-key checks plus a live, signed unknown-key test against the actual production EXE. The service must be available during this release check. No tenant connection is made. Customer keys never enter the private base ZIP; company packaging adds the intended company key to its delivery ZIP.

Signing-key setup refuses an existing remote signing secret, even if the local public configuration is missing. Preserve `licence-service/client-config.json`; rotation is a separate migration requiring replacement EXEs. Read the service manual before restoring or moving the private build workspace.


### Company-specific ZIPs

Use `licence-service/New-CompanyPackage.ps1 -Company 'Example company'` to combine the latest verified licensed release with Easi's key into one customer ZIP. It reuses the company's existing active key, checks the packaged EXE against the live licence service, and prints the delivery path. The generic release remains key-free. See `MAINTAINER-GUIDE.html` for details and revocation commands.


## Two manuals

`INSTRUCTIONS.html` in each customer package is the auditor manual. `MAINTAINER-GUIDE.html` is the single private manual covering releases, company packaging, keys, Cloudflare and troubleshooting. The retired HTML manuals, redirects, old HTML backups and loose auditor previews were removed on 8 November 2026. Only `MAINTAINER-GUIDE.html` and the required `instructions-template.html` remain as HTML files at the workspace root. Customer auditor guides remain inside their packages; successful-release evidence is preserved. Refresh the private manual with `python render-maintainer-guide.py`; the old renderer wrappers have been retired.

## Local Build Manager

Open PowerShell 7 in the Secure build folder and run:

```powershell
.\Start-BuildManager.ps1
```

The local Windows app uses the same release, packaging and key commands described below. It does not require an administrator window. Keep the app in your private maintainer workspace; it is not part of the customer ZIP.

1. In **Build & Package**, refresh versions from your LOA source repository (default `D:\M365-LOA-v2`). Select a named release. Each entry shows its date, evidence status and short revision; details show the full commit.
2. Enter/select the company and choose its existing active key. To create a key for a new company, explicitly select **Create a new key** and confirm the expiry, or choose **No expiry**. For a company that already has keys, issue an additional key deliberately through **Company Keys** first.
3. Click **Create company ZIP**. The app reuses an intact verified release only when its source revision and build inputs match. Otherwise it runs the normal isolated build and checks. Packaging receives that exact release, validates the included key online, and announces the ZIP only after verification.
4. Click **Open output folder** and send the named company ZIP. Let an operation finish before closing the manager; the window remains responsive while it runs.

**Version evidence:** GitHub checks passed means both LOA workflows and their actual Pester/analysis steps passed for that exact default-branch push. Green workflows with skipped or unavailable execution steps show Checks passed; test execution unverified and are not treated as tested defaults. Source tests passed means an intact completed local release contains matching source-test evidence. A version number alone is not test evidence. Unknown or unavailable evidence remains Not verified; the release command still runs all its source/package checks before publishing. The list includes up to 30 recent release points discovered from version declarations/explicit release commits, plus matching local verified build receipts. Later unreleased changes are not silently substituted for a release. Refresh fetches source refs but does not change your current checkout.

**Company Keys:** Refresh the list, select a row and use Issue key, Change expiry, Revoke, Reactivate or Delete revoked key. Expiry input is explicitly UTC. Null expiry appears as No expiry. Changing expiry keeps the existing key. Reactivating a key does not extend its expiry. Deletion requires revocation first, permanently invalidates the key and retains private history. Raw keys are never displayed. Restore a missing private key file from backup before packaging it.

**Status & Help:** Check tools/connections, sign in to GitHub or Cloudflare, or open this manual. Sign-in may open a console/browser; complete it and let the app finish checking access. The Cloudflare check uses a read-only database query. Existing CLI troubleshooting remains applicable.

One operation runs at a time. Failed key operations are not retried automatically because the remote change may already have applied; refresh keys before retrying. Private GUI logs are stored under `licence-service/private/build-manager` and stay out of Git and customer ZIPs. Source-build diagnostic logs remain under `releases/runs`.

To use another local source folder:

```powershell
.\Start-BuildManager.ps1 -SourceRepo 'D:\My-LOA-Source'
```
