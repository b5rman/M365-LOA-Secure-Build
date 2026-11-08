"""Maintained release explanations used by the consolidated manual."""

def release_sections(maintainer):
    start='### Find the tested commit and run the release'
    stop='### Release behavior and options'
    if maintainer.count(start)!=1 or maintainer.count(stop)!=1:
        raise ValueError('The maintainer walkthrough headings changed; update the guide renderer.')
    walkthrough=maintainer.split(start,1)[1].split(stop,1)[0].strip()
    sections=[
      ('prepare','Before you start','Prepare the tested source',r'''
Use the private Windows build machine and **PowerShell 7**. Keep the private build tools unchanged while a release runs.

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
3. **Prepare the Secure edition.** Apply the maintained console, report and in-memory loading adaptations. Unsupported changes stop the run.
4. **Check the source and build.** Run the source suite and compile a fresh native Windows EXE.
5. **Verify the result.** Run launcher and in-memory scenario tests, generate synthetic reports, compare workbook values/types/formulas, and check native integrity and version metadata.
6. **Create the private base release.** Stage the approved files, verify checksums and ZIP contents, then place the verified base release in its versioned publication folder. Use Company ZIP afterwards to prepare the file you send.

### Licence enforcement persists

New releases require `LOA-Licence.key` beside the EXE. The public endpoint and verification key are compiled into the native launcher. The private base release excludes licence keys; company packaging adds the company's key. The licence service must be reachable for the final release check. Use [Licence keys](#licences) to issue, revoke or reactivate keys. Older EXEs remain unchanged.

### Your console changes persist

The maintained adaptations keep the quieter output, meaningful stages, warnings and final paths. The generic heartbeat appears every **60 seconds**. Audit-log collection defaults to **30 minutes**, with `-AuditLogWaitMinutes 60` documented in the operating guide. Redirected Unicode output is explicitly UTF-8.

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


### Maintain this tooling in GitHub

The private source repository is **https://github.com/b5rman/M365-LOA-Secure-Build**. The main audit code remains in its separate repository.

Track only reviewed source paths from `repository-files.json`. The default-deny `.gitignore` excludes keys, actual Cloudflare/client configuration, receipts, company packages, generated builds and caches. Generic manual sources are in `docs/templates`; keep those updated alongside your ignored local manual copies. See the root `README.md` for clean-checkout setup and offline tests.

Before committing changes:

```powershell
Set-Location 'D:\M365-LOA-Secure-Build'
python scripts/check_repository.py --self-test
python scripts/check_repository.py
git diff --cached --stat
```

The guard scans staged files, so stage only the intended source changes first. Keep an independent protected backup of operational configuration, company keys and the Cloudflare database; GitHub intentionally excludes them.
''')]
    return sections
