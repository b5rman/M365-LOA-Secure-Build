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

## Verify changes without customer access

```powershell
python -B -m unittest test_secure_release test_release_licence test_live_gate
npm --prefix licence-service test
python -B -m unittest discover -s licence-service -p test_company_package.py
```

These 52 lightweight tests use synthetic data and do not need real keys or Cloudflare access. Native and source-suite checks run as part of production release creation. Optional live verification utilities contact Cloudflare and create disposable keys; do not treat them as offline tests.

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
