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
- The 52 existing release/service/packaging tests plus five runner regression tests.
- Native C# licence verification and HTTP failure tests, with generated temporary keys and mocked transport.
- Generic maintainer-manual generation and checks for sections, internal links and copy buttons.

It stops at the first failed stage, returns a nonzero exit code and prints the log location. The final summary and individual logs are saved under ignored `checks/runs/<timestamp>/`. Open `summary.json` to see which stages passed and the failing log. Temporary source/test files are removed when the run exits normally, including caught test failures. Fix the failure and rerun the same command.

No production keys, Cloudflare access or tenant connection is used. This checks the tooling; the full native Secure EXE build, audit-source suites and report checks still run through New-SecureRelease.ps1 before distribution.

### GitHub checks and Cubic

`.github/workflows/checks.yml` runs the same Invoke-Checks.ps1 command on the dedicated self-hosted Windows runner labelled `loa-secure-build`. It runs on pull requests and manual dispatch; there is no extra push/after-merge run. A local run is optional before a push. GitHub's automatic run tests its own clean PR checkout instead of the installed build workspace.

Only the repository owner may trigger this job, and pull requests must originate from this repository. Fork PRs and other actors are skipped. The workflow uses a read-only token, a pinned official checkout Action with credential persistence disabled, a 20-minute timeout and no deployment steps or production credentials. It uploads no artifacts or caches. Failed-stage log tails appear in the Actions log. Keep the repository private and inspect any third-party code before bringing it into an owner-triggered branch.

The runner uses the PC's installed Python (3.12+), Node 24, PowerShell 7 and .NET 10; dependency setup is in the clean-checkout instructions above. GitHub currently lists self-hosted runner execution as free; your own machine supplies the compute. See [GitHub billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions). No GitHub-hosted runner or paid allowance is used by this workflow.

### Dedicated runner on the build PC

The private runner installation is `D:\GitHub-Runners\M365-LOA-Secure-Build`, separate from the repository and its private operational files. Its label is `loa-secure-build`; its `_work` folder holds disposable GitHub checkouts. Do not put keys or customer files there. Runner registration credentials belong to that installation and must never be copied into Git or a customer ZIP.

It runs under your normal Windows user account and starts through a Startup shortcut when you sign in. The PC must be awake, online and signed in; jobs queue while the runner is offline. There is no administrator-level Windows service. To start it manually, run:

```powershell
& 'D:\GitHub-Runners\M365-LOA-Secure-Build\Start-Runner.ps1'
```

Use GitHub **Repository Settings > Actions > Runners** to check its online/busy status. The runner's `_diag` directory contains connection diagnostics, and each job prints its check-summary path. Do not share those directories wholesale. Before changing the runner installation, let the active job finish. To disable automatic startup, remove only the **LOA Secure GitHub Runner** shortcut from your Windows Startup folder (`shell:startup`). That does not unregister the runner or stop an already running process; use GitHub's runner removal instructions when retiring the machine.

Wait for **Secure checks** to pass before merging. GitHub reported that enforcing branch protection for this private repository requires upgrading the current plan; until enabled, this is a maintainer rule rather than a GitHub-enforced merge block. Keep the repository private.

Cubic can review the same PR after you grant its GitHub App access to this repository. Review and address its findings alongside the test result. Cubic access and billing are managed separately by the repository owner.

## Build and deliver

```powershell
.\New-SecureRelease.ps1 -SourceRef '<tested-main-repo-commit>' -SourceRepo 'D:\M365-LOA-v2'
.\licence-service\New-CompanyPackage.ps1 -Company 'Example company'
```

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
