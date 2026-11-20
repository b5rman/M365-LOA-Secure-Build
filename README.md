# M365 LOA Secure build tooling

Private source repository for the native Secure launcher, isolated Windows release pipeline, company packaging and online key administration. The audit engine remains in the separate M365-LOA-v2 repository.

## Repository boundaries

Only reviewed files named in repository-files.json are tracked. A default-deny .gitignore keeps local account configuration, all keys, company receipts/packages, customer files, source snapshots, EXEs and dependency caches out of Git. scripts/check_repository.py inspects the Git index before publication. Local paths are not a substitute for that check: never force-add private files.

The real licence-service/client-config.json is excluded even though it contains only a public verification key and endpoint. The repository contains no deployed signing or licence key. Configuration examples contain placeholders only. Generated native-test vectors and encrypted launcher payload/key files are also excluded.

## Set up a clean Windows checkout

Use PowerShell 7.2+, Git, Python 3.12+ and Node.js 24. Native release builds additionally need .NET 10 and the Windows C++/NativeAOT toolchain, plus the PowerShell modules required by the selected audit-source commit.

```powershell
git clone https://github.com/b5rman/M365-LOA-Secure-Build.git 'D:\M365-LOA-Secure-Build'
Set-Location 'D:\M365-LOA-Secure-Build'
python -m pip install -r requirements.txt
npm --prefix licence-service ci --no-fund --no-audit
.\scripts\Initialize-Workspace.ps1
python render-maintainer-guide.py
```

The initializer creates missing local manual sources and a placeholder Wrangler configuration. It never overwrites existing files. The maintainer manual can render without the audit-source snapshot because its static brand assets are tracked. For documentation changes, update the generic docs/templates sources as well as any local customized copies.

Restore the existing licence-service/client-config.json, private key files and correct Wrangler configuration from a separate protected backup. Authorize Wrangler with the account/D1/Workers scopes documented in the manual. Do not run setup-signing.mjs during recovery: generating a different signing key would make existing EXEs reject responses. For a genuinely new service, first provision its database/schema and Worker configuration, then follow an explicitly planned first-time signing setup.

Clone/update M365-LOA-v2 separately. The production command reads the selected committed revision, so runtime-source and snapshot-baseline.json from the original local workspace are not required for a new isolated release. Generated audit guides use the source captured inside that build.

## Run the checks locally (same command as GitHub)

To run checks by hand, use PowerShell 7 on Windows with the prerequisites above installed. The dedicated self-hosted runner is needed only when GitHub triggers them automatically. New source files must be reviewed, added to repository-files.json and .gitignore, and staged before the command can include them. Edits to already tracked files are tested even before you commit them.

```powershell
Set-Location 'D:\M365-LOA-Secure-Build'
.\Invoke-Checks.ps1
```

The command creates a temporary source-only Git checkout from your tracked working files. It rejects private paths, detected secrets and file links before copying anything. Untracked customer files and operational configuration are excluded. It runs:

- Publication guard and its nine self-tests.
- Syntax checks for all tracked Python, JavaScript and PowerShell sources.
- Release, service, packaging and runner regression tests.
- Compilation of the real launcher source/project with synthetic resources, including a deliberate compile-error regression. This is a managed build; distribution still requires the full NativeAOT release build.
- Native C# licence verification and HTTP failure tests, with generated temporary keys and mocked transport.
- Generic maintainer-manual generation and checks for sections, internal links and copy buttons.

It stops at the first failed stage, returns a nonzero exit code and prints the log location. The final summary and individual logs are saved under ignored `checks/runs/<timestamp>/`. Open `summary.json` to see which stages passed and the failing log. Temporary source/test files are removed when the run exits normally, including caught test failures. Fix the failure and rerun the same command.

No production keys, Cloudflare access or tenant connection is used. This checks the tooling; the full native Secure EXE build, audit-source suites and report checks still run through New-SecureRelease.ps1 before distribution.

### GitHub checks and Cubic

`.github/workflows/checks.yml` runs the same Invoke-Checks.ps1 command on the dedicated self-hosted Windows runner labelled `loa-secure-build`. It runs on pull requests and manual dispatch; there is no extra push/after-merge run. A local run is optional before a push. GitHub's automatic run tests its own clean PR checkout instead of the installed build workspace.

Only the repository owner may trigger this job, and pull requests must originate from this repository. Fork PRs and other actors are skipped. The workflow uses a read-only token, a pinned official checkout Action with credential persistence disabled, a 20-minute timeout and no deployment steps or production credentials. It uploads no artifacts or caches. Failed-stage log tails appear in the Actions log. Keep the repository private and inspect any third-party code before bringing it into an owner-triggered branch.

The runner uses the PC's installed Python (3.12+), Node 24, PowerShell 7 and .NET 10; dependency setup is in the clean-checkout instructions above. GitHub currently lists self-hosted runner execution as free; your own machine supplies the compute. See [GitHub billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions). No GitHub-hosted runner or paid allowance is used by this workflow.

### Dedicated runner on the build PC

The private runner installation is `C:\GitHub-Runners\M365-LOA-Secure-Build`, separate from the repository and its private operational files. Its label is `loa-secure-build`; its `_work` folder holds disposable GitHub checkouts. Do not put keys or customer files there. Runner registration credentials belong to that installation and must never be copied into Git or a customer ZIP.

It runs as the built-in **Network Service** account through a Windows service, rather than as your Windows user. The installer grants that account access to the runner folder and explicitly denies it the Secure build workspace, main audit workspace and older Secure/Colleagues installations. The workflow verifies the service identity and denied workspace access before testing. The owner/same-repository condition is an additional filter, not the security boundary: PR authors can edit workflow files.

The service starts with Windows. Your PC must be awake and online; you do not need to remain signed in. For first-time restricted service setup, open **PowerShell 7 as Administrator** under the maintainer account already authenticated to GitHub CLI, then run:

```powershell
& 'D:\M365-LOA-Secure-Build\scripts\Install-RunnerService.ps1'
```

Run this only when the runner is idle. This is a one-time provisioning command: it records a marker outside the job-writable runner folder and refuses attempts after granting service access. A failed pre-grant attempt can resume only while the marker confirms no service access was granted, no service exists, and the runner ACL still grants access only to the maintainer, Administrators and SYSTEM. It also checks Windows service registration before executing any runner tools, so a fresh checkout cannot bypass that protection. For recovery, provision fresh verified runner binaries and dependencies; never run a previously job-writable interpreter or config.cmd as Administrator. Inspect installation errors before proceeding; do not bypass the marker. The script requires the official runner package to be already installed at the path above, verifies repository identity, prepares its own Python environment, restricts its access, and registers a Network Service runner. It removes the old sign-in shortcut. It does not modify the other runners on this PC. Registration tokens are requested at runtime and are never stored in the repository.



### Refresh remotely without a Windows administrator prompt

With the existing Secure runner online and idle, use an ordinary PowerShell 7 window under your maintainer account:

```powershell
& 'D:\M365-LOA-Secure-Build\scripts\Update-RunnerIsolation.ps1' -UseExistingRunner
```

Keep the runner service running for this option. GitHub CLI must be signed in as the repository owner. Commit and push the reviewed source first; the command checks that the local branch matches GitHub. It creates a protected local candidate list, then asks the existing Network Service runner to verify read/write denial. Only a random request ID goes to GitHub; file paths and contents remain local. A successful result must match the candidate hash, file count and service identity before the list replaces the previous manifest.

An incomplete or failed refresh leaves the old list intact and blocks normal checks with an incomplete-refresh message. Inspect the manual verification job in GitHub Actions and retry this same command after correcting the reported problem. The next attempt uses a new request ID. Do not remove the pending marker or edit the file list by hand. If the runner is offline or busy, the command stops before starting a refresh; retry when it is available. This option does not create a scheduled task, reinstall the service or change private-file permissions.

The administrator method below remains available for first installation or maintenance when the existing runner cannot be used. After an unsuccessful runner refresh has ended, the administrator refresh can repair permissions and supersede its pending request. Normal checks resume once the new list passes verification.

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

The administrator refresh applies the Network Service deny to the four build workspaces that exist. It preserves existing denies. For an alternate release directory, run the administrator refresh with `-AdditionalRoot 'E:\LOA-Releases'`. Both refresh modes then verify sensitive files there. The unelevated `-UseExistingRunner` refresh cannot add directories or change their permissions. If a registered directory is renamed or removed, restore the directory and its contents at the registered path and run the administrator refresh again. Register any new destination before moving release files there, and keep the old registered directory present.

If a refresh fails, keep the runner stopped until a refresh succeeds; then restart it with the command above. Inspect the reported permissions or linked path before retrying. Do not rerun the installation command, edit the probe list by hand, or relax the deny rules. Existing installations temporarily use the old list until the first successful refresh; the GitHub job prints a migration warning in that case. New installations use the protected list immediately. Successful refresh records that migration is complete; if the protected manifest is later missing, checks fail instead of returning to the old list.

Use GitHub **Repository Settings > Actions > Runners** to see online/busy status. Windows **Services** controls start/stop/restart; the service name is in `service-install-result.json` in the runner folder. Stopping/starting it needs administrator rights. Installation diagnostics are in `service-install.log`, runner diagnostics in `_diag`, and each job prints its check-summary path. Let active jobs finish before maintenance. When retiring the PC, remove the runner using GitHub's documented runner-removal process.

Wait for **Secure checks** to pass before merging. GitHub reported that enforcing branch protection for this private repository requires upgrading the current plan; until enabled, this is a maintainer rule rather than a GitHub-enforced merge block. Keep the repository private.

Cubic can review the same PR after you grant its GitHub App access to this repository. Review and address its findings alongside the test result. Cubic access and billing are managed separately by the repository owner.

## Build and deliver

```powershell
.\New-SecureRelease.ps1 -SourceRef '<tested-main-repo-commit>' -SourceRepo 'D:\M365-LOA-v2'
.\licence-service\New-CompanyPackage.ps1 -Company 'Example company'
```

For an alternate output folder, supply the same `-ReleaseRoot 'E:\LOA-Releases'` to both commands. Packaging accepts only verified ZIPs beneath that root's `published` directory.

Send the completed company ZIP, not the private base release or this repository. The existing local workspace contains the current operational manuals and configuration; those stay ignored by Git.

## Make and publish changes

Work on a codex/ branch, run the lightweight checks, and review the diff. Add a new maintained source path to repository-files.json and its matching .gitignore allow rule before staging it.

```powershell
git add -- <reviewed-source-paths>
python scripts/check_repository.py --self-test
python scripts/check_repository.py
git diff --cached --stat
git commit -m 'Describe the change'
git push
```

The tracked pre-commit hook runs the staged-file guard when enabled with `git config core.hooksPath .githooks`. This is defense in depth; inspect what you stage. Do not put tokens, licence keys, customer configuration or receipts into commits, even in this private repository.

Keep a separate protected backup of your company keys, Cloudflare database/history and operational configuration. GitHub holds the maintained code, not those recovery materials.

## Local Build Manager

Run `pwsh -NoProfile -File .\Start-BuildManager.ps1` for the Windows maintainer app. It selects named LOA release versions, creates verified company ZIPs and manages keys using the existing commands. See **Local Build Manager** in the maintainer HTML guide. Private files stay in the existing private workspace.
