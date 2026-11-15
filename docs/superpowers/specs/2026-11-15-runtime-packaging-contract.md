# Supported LOA runtime packaging contract

The LOA source repository owns its runtime file inventory, test-module pins, Standard/Secure output profiles and supported memory-loading hooks. Secure owns native compilation, encryption, licence enforcement and release verification. Adding unrelated developer tools must not require Secure edits. Missing runtime resources and unknown contracts fail before a build or key operation.

## Interface

`packaging/loa-runtime-contract.json`: schemaVersion=1, memorySourceVersion=1, entryPoints audit=Invoke-M365LOA.ps1 and auditLogProbe=tools/Invoke-AuditLogProbe.ps1; profiles Standard/Secure; classSource modules/Classes.psm1; moduleDirectory modules; scenarioDirectory scenarios; explicit moduleFiles/scenarioFiles inventories and memoryTestFiles (Classes, Scenarios, ScenarioEngine); reportScripts the three Secure postprocessors; dataFiles the four currently extracted resources; testModules the four CI pins; nodeTestDependencies docx=9.6.1 installed only in the isolated build clone, with npm lifecycle scripts disabled.

`tools/Export-LoaRuntime.ps1 -SourceRoot -OutputDirectory -Mode Disk|Memory|MemoryTests [-ContractPath]` exports only declared runtime inputs. Disk preserves bytes. Memory removes only approved Classes using-statements and rewrites actual PSScriptRoot AST variables to the existing per-role global roots. It prints JSON with schemaVersion, mode, files (relative path to SHA256) and scenarioCount. It rejects traversal, links, collisions, unsupported using statements and undeclared file types in runtime directories. It never executes an audit.

Source hooks formally adopt Test-LoaMemoryFile, Get-LoaMemoryText, Get-LoaMemoryScript, Import-LoaMemoryModule and Get-LoaMemoryScenarioFiles when LOA_RUNTIME_HOST=MemoryV1. Explicit OutputProfile Standard|Secure defaults to Standard. Secure preserves existing console choices, 30-minute default only when not explicitly overridden, unique working/deliverables folders, three default reports and delayed failure after privacy/session cleanup. Standard behavior stays unchanged. Environment profile is restored on all exits.

Secure schema 1 path invokes that exporter without secure-source.patch or legacy source regex replacements. Legacy builds are restricted to explicitly pinned reviewed commits, including original v0.9.235 db08301fd3fd128f9abbf6debb490a75103bea26. No release tag or source history is rewritten.

Compatibility is bound to the exact source commit. The builder shows it separately from test evidence, retains an existing selection by SHA on refresh, and rechecks before remote key operations. Package reuse still binds the complete tool hash and source commit.

## Acceptance

Focused regression tests; full applicable local suite/analysis; independent reviews. Build original v0.9.235 EXE and company ZIP using its existing private key. Verify exact package membership, executable metadata, native loading and report parity, and online licence check. No tenant audit or key issuance. Keep private files out of both repositories.
