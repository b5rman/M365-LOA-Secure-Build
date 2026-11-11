# Local Build Manager Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans in this session.

**Goal:** A basic local Windows UI for selecting a LOA version, producing a verified company ZIP, and managing keys.
**Architecture:** PowerShell WinForms UI with a Python controller that calls existing PowerShell commands using argument arrays. JSON lines carry allowlisted results/progress to a responsive UI. No cloud API changes.
**Tech Stack:** Existing PowerShell 7, Python 3.12+, WinForms, Git/gh, Node/Wrangler.
**Spec:** ../specs/2026-11-11-local-build-manager-design.md (approved).

## Global constraints

Local maintainer only; no elevation; no raw key display/logging; no customer artifacts in Git. Exact commits behind named versions. Source checks remain mandatory before publication. One active operation, no unsafe cancellation or automatic mutation retry. No production mutations during validation.

## Review focus

- Same version on later unreleased commits: retain the release point, never substitute HEAD.
- Green PR or stale successful runs: unknown until exact default-branch evidence is proven.
- Paths/company labels containing spaces or shell syntax: argument arrays, no shell evaluation.
- Failed remote mutation may already have applied: require a key refresh, no automatic retry.
- Existing archive from changed tooling: rebuild if full compatibility cannot be proven.

## Task 1 — Controller and tests

Files: builder/core.py, builder/cli.py, test_builder.py.
Interfaces: discover_versions(source, refresh=False) -> list of version/commit/date/evidence records; evidence_status(runs, commit, branch) -> string; command_for(workspace, action, request) -> argv; execute(request, emit) -> allowlisted result; redact(text) -> safe text.
- [ ] Write tests for version transitions in real temporary Git repositories, exact evidence matching, key argument validation, redaction and output receipt verification. Run and observe failures.
- [ ] Implement pure validation and subprocess controller; use existing commands, explicit archive path and safe JSON boundaries. Add locking/private storage and isolated verified-release reuse.
- [ ] Run python -m unittest test_builder -v; expected all pass.

## Task 2 — Windows UI and process lifecycle

Files: Start-BuildManager.ps1, builder/BuildManager.ps1, builder/Ui.psm1, builder/Test-Ui.ps1.
Interfaces: launcher accepts Workspace and SourceRepo; UI starts Python controller with UTF-8 JSON request over stdin, reads JSON lines asynchronously via polling, renders progress/result/error; action names versions/list/package/Issue/SetExpiry/Revoke/Reactivate/Delete/status.
- [ ] Write executable UI/controller smoke tests: one busy job, response handling, malformed output, mutation failure requires refresh; run RED.
- [ ] Implement three tabs, UTC expiry dialog, deliberate new-key selection, confirmations for revoke/delete, responsive busy state, safe close guard and sign-in actions.
- [ ] Run pwsh -NoProfile -STA -File builder/Test-Ui.ps1; expected pass. Inspect rendered Windows window without real mutations.

## Task 3 — Integration, manual and review

Files: scripts/run_checks.py, .gitignore, repository-files.json, docs/templates/MAINTAINER.md, render-maintainer-guide.py, README.md, design/plan documents.
- [ ] Integrate backend/UI tests in source-only shared check suite and allowlist only new source files.
- [ ] Add GUI launch and version/key instructions to generated maintainer manual.
- [ ] Run Invoke-Checks.ps1; expected every stage passed; perform read-only live metadata/auth verification.
- [ ] Obtain independent normal/adversarial review and final synthesis; fix verified findings with targeted regression tests, then affected checks.
- [ ] Commit and publish feature PR within existing authorization; leave merge to owner.

## Execution ledger

Pre-flight: Task 2 consumes Task 1 JSON protocol; Task 3 adds both suites. No other shared writer.
Ruling: execute inline under the user's implementation approval; no additional plan or execution-method confirmation needed (developer autonomy instructions).
Ruling: prefer rebuilding over reusing when current tool hash compatibility cannot be established. Existing verified source receipts can inform the list independently of archive reuse.

Task 1: controller implemented; regression suite covers exact revisions, real workflow steps, expiry epochs, safe arguments, receipts, archive reuse and complete process lifecycle.
Task 2: WinForms UI implemented; process/controller tests cover busy gates, uncertain mutation refresh, malformed responses and explicit multi-key selection. Synthetic layout rendered and inspected. Read-only live version/key-list and GitHub/Cloudflare status verified. Desktop automation cannot enumerate the tool-launched windows; direct process state and native render tests were used, not a claimed desktop click-through.
Task 3: shared suite expanded from 10 to 12 stages; all passed before final review fixes. Full final suite will run again after fixes.
Ruling: native worktree service did not return a checkout; terminated the pending request and used a dedicated feature branch in the clean Secure workspace. Main and all private release/key files preserved.
Review findings on 005c608: multiple-key default selection, missing persisted failure/log path, wrapper timeout abandoning backend children, and workflow success despite skipped execution. Added targeted tests and fixed all four. Mutation/package commands now wait through backend-owned stage timeouts/rollback; read-only timed-out process trees are stopped.
