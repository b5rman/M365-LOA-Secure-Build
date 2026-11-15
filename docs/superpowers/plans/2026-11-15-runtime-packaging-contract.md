# Runtime packaging contract implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement task-by-task.

**Goal:** Make routine LOA version packaging independent of unrelated repository layout changes and fragile upstream text patches.

**Architecture:** LOA owns a versioned runtime manifest, profile and memory exporter. Secure validates and consumes it; a pinned legacy bridge supports existing v0.9.235. Build Manager separates source-test evidence from compatibility.

**Tech Stack:** PowerShell 7, Pester 5.7.1, Python, native .NET launcher.

**Spec:** docs/superpowers/specs/2026-11-15-runtime-packaging-contract.md

## Global constraints

- Preserve Standard CLI behavior, licence enforcement, source and native gates, customer data exclusions and 60-second launcher heartbeat.
- Original v0.9.235 is db08301fd3fd128f9abbf6debb490a75103bea26; new source contract is a separate commit.
- One writer per owned code area; serialize commits, pushes, integration and shared-cache tests.

## Review focus

- New unrelated tools must not block a supported contract (Task 2 fixture).
- A selected SHA must survive refresh; missing selections must not silently downgrade (Task 3 UI fixture).
- Nested functions and braced/expandable root variables must resolve in memory (Task 1 exporter fixtures).
- Malformed contracts and missing actual dependencies fail before key access (Tasks 1-3 negative fixtures).
- Partial reports and failures preserve cleanup and do not publish incomplete deliverables (Task 1 output fixtures and Task 4 parity).

### Task 1: Source-owned runtime contract and hooks

Owner: source implementer, D:/M365-LOA-v2-runtime-contract.
Files: packaging/loa-runtime-contract.json, tools/Export-LoaRuntime.ps1, modules/SecureReports.psm1, Invoke-M365LOA.ps1, existing runtime import/console sites, tests/RuntimePackaging.Tests.ps1, focused existing guards/docs.
Produces: exact exporter and manifest interface in spec.
- [ ] Add failing profile/exporter/hook tests; observe failures.
- [ ] Implement explicit profile and resource hooks preserving file/BOM conventions.
- [ ] Test AST transformations, malformed inputs, disk/memory execution and output behavior.
- [ ] Run source full suite and analyzer; record exact head and counts.

### Task 2: Secure source compatibility and exporter consumption

Owner: root, Secure feature branch.
Files: source_compatibility.py, test_source_compatibility.py, release_support.py, secure_release.py, prepare-memory.py, memory-loader.ps1, verification tooling, release-assets/legacy-contracts.json, publication manifest.
Produces: check_revision(source,commit,tool) -> {compatible,reason,contract,source_commit}; shared tool_input_hash; source exporter path selected by supported contract only.
- [ ] Write and run failing fixtures for unknown schema, missing resources, unrelated tools, traversal and pinned legacy selection.
- [ ] Implement strict validation against Git objects and immutable source snapshot.
- [ ] Consume source exporter and pins; keep original legacy adapter isolated and exact-commit gated.
- [ ] Run focused Python and actual prepared-memory/source contract tests.

### Task 3: Builder compatibility and selection

Owner: builder implementer; owns builder/core.py, BuildManager.ps1, Ui.psm1, Test-Ui.ps1 and test_builder.py.
Consumes: Task 2 check_revision API. Produces: separate row compatibility result, retained SHA selection, early package rejection without key-refresh warning.
- [ ] Write failing controller and actual UI fixtures.
- [ ] Implement display, selection and backend recheck; preserve existing test-evidence rules.
- [ ] Run focused controller/UI tests; integrate sequentially.

### Task 4: Integration, release and review

Owner: root after all writers join.
- [ ] Freeze source and Secure heads; run required suites and independent reviews.
- [ ] Test the contract-bearing source path with native/memory report parity.
- [ ] Build exact original v0.9.235 through updated release command; inspect all source/native verification receipts.
- [ ] Build company ZIP with existing key; verify metadata, membership, hashes and online check.
- [ ] Refresh runner private-path isolation after artifacts stabilize.
- [ ] Publish scoped PRs and bind reviews/checks to exact heads. User retains merge authority.

## Ledger

PR #5 Cubic findings fixed before root work; head fc0670ac1da06c2cc1c6f781461ef61397d17d31. Separate branch keeps root work out of PR #5. Native worktree creation timed out; registered Git worktree fallback preserves main checkout. The approved design is being executed without another permission stop. Task 1 and Task 3 use independent writers; root owns Task 2 and integration.

Review fixes: require declared module/scenario inventories, reject directory-case aliases before Windows checkout, use manifest Pester pin for memory tests, and use source-owned MemoryTests export instead of upstream test-description anchors. Legacy adapter stays unchanged.

Actual v0.9.235 acceptance exposed a skipped new report test (missing docx in isolated checkout): 16,671 passed, zero failures, 95 skips. The build correctly stopped. Root fix adds source-owned nodeTestDependencies and installs exact docx in the isolated clone with lifecycle scripts disabled, then verifies import. Do not expand the skip allowlist.
