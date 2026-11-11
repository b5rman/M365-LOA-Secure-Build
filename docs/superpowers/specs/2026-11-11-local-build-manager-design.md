# Local LOA Build Manager — version 1 design

Date: 2026-11-11
Status: Approved by owner; implementation in progress.

## Intent and agreed scope

Bruno wants a basic, functional local Windows application for maintaining Secure packages and company keys. Select a named LOA version instead of copying a commit SHA. Reuse existing tested build, package and key commands. The app runs on the existing build PC as the maintainer, without elevation.

Three areas: Build and Package, Keys, and Status/Logs. No remote administration, hosted UI, automatic updates, installer, Cloudflare service changes, or redesign of the existing licence protocol in version 1. Existing CLI commands remain available. The GUI is maintainer tooling and is never included in customer ZIPs.

## Approaches and choice

1. Local Windows UI using existing PowerShell commands: recommended and accepted in conversation. Smallest operational change; uses installed PowerShell 7 and Windows UI libraries.
2. Local browser UI: possible, but introduces a localhost server and request/authentication protections for key mutations without a requirement for browser access.
3. Hosted UI: rejected for version 1; user explicitly chose local use. Would also need new authenticated administration APIs and still require Windows for builds.

Implementation recommendation: PowerShell 7 with WinForms, started by a small launcher in the Secure workspace. No new web server or UI package dependency. Exact visual styling and internal file names are left to the implementer. Use a UI-independent controller layer for tests and safe process invocation.

## Existing contracts

- New-SecureRelease.ps1 accepts SourceRef, SourceRepo, optional Version and ReleaseRoot. It resolves an exact commit, clones it in isolation, runs source tests and native/package checks, and publishes only on success. A run/result.json records commit, version, steps, status, output ZIP and hash.
- New-CompanyPackage.ps1 accepts Company, LicenceId, ReleaseZip, ExpiresAt and ReleaseRoot. It verifies the base archive, resolves/reuses a key, validates the packaged EXE online, and returns a JSON receipt. It can issue a new key if none is selected; failure after fresh issuance attempts revocation.
- Manage-LoaLicence.ps1 supports Issue, List, Revoke, Reactivate, SetExpiry and Delete. Delete requires an already revoked key and explicit confirmation. History remains private.
- Cloudflare access uses the existing Wrangler login/configuration. No new API credential storage is needed.
- Repository publication is default-deny: source additions must be explicitly allowed in .gitignore and repository-files.json. Generated GUI state/logs remain ignored and private.

## Version discovery and evidence

Observed: the LOA repository has versioned release commits and CHANGELOG.md with Current: **vX.Y.Z**, but no local tags or published GitHub Releases were returned during inspection. Several later commits retain the same version and contain unreleased changes. A green pull-request check does not automatically prove that a different merged commit was tested.

Version 1 discovers release points from changes to the declared Current version along the default branch first-parent history. Read each candidate's CHANGELOG.md at its exact commit; do not trust a commit message as the version authority. Default branch comes from the configured repository remote, not a hardcoded main/master name. Explicit release commits with the same declared version can be retained with date/revision disambiguation; never silently substitute the current branch tip for a selected release point. Historical completed Secure release receipts can also identify exact previously tested source revisions, provided their evidence and version match.

Each row shows version, date and evidence status. Details show full source commit and evidence links/paths. Duplicate version numbers remain separate rows with a date/short revision suffix. Unreleased branch-tip changes are not silently called a released version.

Use precise evidence labels:
- Source tests passed: a validated complete local release/source-suite receipt for that exact commit.
- GitHub checks passed: successful required LOA Pester and static-analysis workflows for the exact candidate, preferably default-branch push runs. Latest applicable attempts must be completed and successful; failed, cancelled, pending, missing, partial or unreachable evidence never becomes passed. PR-head-only evidence is not reused for another commit. A green job that skipped actual execution is not called a full source test run.
- Not verified / Checks failed / Checks running as appropriate.

Default to the newest candidate with verified evidence. If none exists, show candidates as unverified and offer Build and verify; the normal release command tests the exact source before publication. Thus no manual SHA entry is required and no unverified output is published. Never use a user checkbox as proof of passing tests.

Refresh fetches remote refs without changing the user's working branch or files, then updates metadata. Capture and retain the selected full commit throughout the operation; later ref changes must not change the build input. GitHub access errors leave evidence unknown and provide a sign-in action/instruction; cached metadata displays its age. Offline operation can use already local source and verified receipts, but company packaging still requires the online licence service.

## Build and Package

Fields: LOA version selector, company, and key selection (existing eligible company key or explicit Create new key). Optional expiry is shown when creating a key. A visible summary states whether this operation will reuse or create a key before execution.

Button: Create company ZIP. Steps:
1. Validate inputs, prerequisites and exact selected source revision.
2. Reuse a verified Secure release only if its source revision, relevant current build inputs/configuration and archive integrity match. Otherwise build through New-SecureRelease.ps1. Reuse must not bypass a changed launcher, overlay, public signing configuration or other build input. If compatibility cannot be established reliably, rebuild.
3. Pass the exact returned/selected release ZIP to New-CompanyPackage.ps1; never let its latest-release default select a different version.
4. Report success only from a successful process plus validated completed receipt and existing matching output. Offer Open output folder, and show the exact ZIP filename.

One active operation across the GUI; controls prevent duplicate starts. Long operations run outside the UI thread. Show stages, elapsed time and safe progress text; do not invent percentages. No hard Cancel button in version 1: window close while an operation runs explains that it is still running and keeps the app open. No automatic retry of mutations or failed packaging. A failed operation shows its failing stage and a safe log location. If issuance may have succeeded remotely, refresh keys before another attempt.

## Keys

Grid: company/label, ID, active/revoked/deleted status, expiry (No expiry for null), and expired indication separate from stored status. Never display raw key values. Refresh after each mutation; on error treat outcome as uncertain until refreshed.

Actions: Issue; Extend/change expiry; Remove expiry; Revoke; Reactivate; Delete revoked key. Use existing scripts and validation. Require selecting one exact ID. Expiry controls clearly show date/time and timezone, converting to explicit UTC; do not silently choose an end-of-day interpretation. Revoke and Delete show a concise confirmation with company and key ID; Delete explains that history is retained and the key cannot be restored. Deleted entries are optional read-only history. Reactivating an expired key does not silently extend its expiry.

Packaging an existing key requires the matching private key file locally. If missing, explain that it must be restored from private backup; do not generate a replacement silently. Multiple eligible keys require explicit selection. New-key creation is deliberate and never a side effect of a refresh.

## Status, authentication and storage

Show availability of PowerShell, Git, Python/build dependencies, Node, .NET, gh and local Wrangler; source/workspace paths; GitHub and Cloudflare access status. Read-only auth probes must not mutate cloud data. Explicit sign-in buttons may launch existing gh/Wrangler browser login; refresh afterwards. No elevation request, runner setup or automatic dependency installation.

Use fixed trusted script paths and structured process argument lists, with no Invoke-Expression or interpolated shell command strings. Keep secrets out of arguments, UI, logs and source control. Only allowlisted result fields reach the UI. Sanitize diagnostics and redact licence-key/token patterns before storing/displaying them. Logs/settings live in an ignored protected maintainer-private directory, never customer output or a tracked file. Bound log output to avoid freezing the UI. Existing backend private-file protections remain in force.

No key mutations, real key issuance, cloud deployment or company ZIP rebuilding is needed to develop or test the GUI. Live verification should be read-only unless the user later explicitly selects a mutation in the GUI or authorizes a test key.

## Validation and acceptance

Automated tests cover version extraction and duplicate revisions; exact-commit evidence matching; latest failed/pending/missing checks; no accidental PR-to-merge evidence reuse; paths with spaces and hostile argument text; process failure/partial JSON; secret redaction; correct key ID and expiry arguments; no duplicate job; exact ZIP selection and build reuse compatibility; uncertain mutation outcome requiring refresh.

Use fake processes/fixtures for mutations. Add the tests to the existing local and GitHub check command. Existing build and service tests remain the source of truth for their own behavior.

Perform a Windows UI smoke check for start, version/key list display using safe fixtures or read-only access, responsive progress, disabled busy controls, errors and opening a known output folder. Test without revealing keys or changing production licence records.

Update the canonical maintainer guide with launching the app and the basic version/company/key workflow; retain CLI instructions and auth troubleshooting. Source files pass the existing publication guard. Deliver through the normal Secure repository PR/review process; no automatic merge.

Accepted when a maintainer can select a named source version, see honest evidence status, create a verified company ZIP through existing commands, and administer keys without copying commands, while the GUI preserves existing package and secret-handling guarantees.

## Decisions left to implementation

Layout, control sizes, file decomposition, test fixtures and bounded pagination are implementation choices. Add only minimal machine-readable adapters where existing output contracts require them, preserving CLI compatibility. If evidence discovery is unavailable, label it unknown and use Build and verify; do not weaken the publication checks. No extra features require invention for version 1.
