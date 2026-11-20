# LOA licence administration

Private HTML manual: [Maintainer guide](../MAINTAINER-GUIDE.html#licences). This Markdown file is the maintained licence-content source; the HTML guide also covers releases and company packaging.

This private service controls whether a licensed Secure EXE may start a new audit. It runs in the maintainer's Cloudflare account. Each audit requires an online check. Revocation affects the next validation; already running audits finish and existing reports remain accessible.

## Your service

- Worker: `loa-licence-service`
- Database: `loa-licences` (Western Europe placement hint)
- Validation: `https://YOUR_WORKER.YOUR_SUBDOMAIN.workers.dev/v1/validate`
- Project: `D:\M365-LOA-Secure-Build\licence-service`
- Uses Cloudflare's free plan; no paid plan was enabled. Free limits and outages can prevent validation. The health endpoint reports deployment availability, not database/signing health.

## Issue a company key

### Send one company-specific ZIP

To create a ready-to-send package containing the verified EXE and the company's licence key:

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\New-CompanyPackage.ps1' -Company 'Example company'
```

The command selects the ZIP in the most recently modified publication folder, verifies its completion receipt and ZIP/file checksums, and packages the company's key beside the EXE. If the newest candidate fails validation, packaging stops instead of choosing an older release. It tests the EXE's online licence check without connecting to a tenant. It prints the finished ZIP path and licence ID. Send only that ZIP; the recipient extracts it and follows INSTRUCTIONS.html. No separate key attachment is needed.

The first package for a new company issues a key. Subsequent packages reuse the unique existing active key for the same company name, so one revocation covers those versions. If several matching keys exist, specify `-LicenceId '<licence UUID>'`. Revoked or expired keys stop packaging. Use Reactivate for a revoked key and SetExpiry to renew an expired key. The packaging command's `-ExpiresAt` option is supported only when issuing the first key; later expiry changes use Manage-LoaLicence.ps1.

For a release built with a custom output root, pass the same `-ReleaseRoot 'E:\LOA-Releases'` to `New-CompanyPackage.ps1`. Only ZIPs under that root's `published` directory are accepted. To include this directory in build-PC runner isolation, run the administrator isolation refresh with `-AdditionalRoot 'E:\LOA-Releases'`.

Use `-ReleaseZip 'D:\...\M365-LOA-Secure.zip'` to select another verified release under the private releases/published directory. The command never edits that source ZIP. Company ZIPs are stored under `private\company-packages`; they contain a bearer key and should only be sent to the intended company. They contain no tenant connection files, certificates, reports or administrator credentials.

Revoke or reactivate using the same commands below and the company's licence ID. Company name, licence ID, expiry and release details stay in the private RECEIPT.json beside the ZIP, together with file hashes and the successful native licence check. COMPANY-LICENCE.json, RELEASE.json and the standalone LICENSE text file are not included in customer ZIPs. Packaging keeps the base release provenance in the private receipt, adds LOA-Licence.key and recalculates the checksums. The resulting customer ZIP contains seven files. The original LICENSE stays in the private base release; embedded third-party notices remain intact.

#### What the company receives

The finished company ZIP contains **seven files**:

| File | Purpose |
| --- | --- |
| `M365-LOA.exe` | Secure executable. |
| `LOA-Licence.key` | Company key; keep it beside the EXE. |
| `README.md` | Short operating instructions. |
| `INSTRUCTIONS.html` | Auditor HTML manual. |
| `App registration/LOA-App-Registration-Setup.ps1` | Customer setup script. |
| `data/M365SkuPricing.csv` | Standard pricing. |
| `SHA256SUMS.txt` | Checksums of the other six files. |

Send only the company ZIP printed by the command. Keep `RECEIPT.json` and the private base release on the build machine. Neither `COMPANY-LICENCE.json`, `RELEASE.json` nor the standalone `LICENSE` file is delivered. The auditor instructions do not contain the old "The existing LICENSE terms apply" sentence.

### Issue a standalone key instead


Open PowerShell 7 and run:

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action Issue -Name 'Company name'
```

The command prints a licence ID and the path of its key file. It deliberately does not print the key itself. Copy that file separately to the recipient and name it `LOA-Licence.key` beside `M365-LOA.exe`. Treat it as a secret: anyone holding it can use it. Keys are portable; this version does not bind them to a device or M365 tenant.

For an expiry date, add `-ExpiresAt '2027-12-31T23:59:59Z'`. This is UTC. Without this option the key lasts until revoked. Each company should receive a different key so you can revoke it independently.

## Manage existing keys

List the IDs and statuses without revealing key values:

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action List
```

Revoke a key using its ID from that list:

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action Revoke -LicenceId '<licence UUID>'
```

The command returns the new status. The next validation that starts after the database update refuses the key. A validation already in progress may finish using the decision it has obtained.

Restore a revoked key:

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action Reactivate -LicenceId '<licence UUID>'
```

Reactivation does not extend an expiry date. Use SetExpiry below if a revoked key has also expired. If any command fails, check List before retrying: a remote change may have succeeded even if the client did not receive its confirmation.

### Extend or change expiry without replacing the key

Choose the existing ID from List and set a future UTC date:

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action SetExpiry -LicenceId '<licence UUID>' -ExpiresAt '2027-12-31T23:59:59Z'
```

This changes the server record. The company keeps the same key, EXE and ZIP; nothing needs to be resent. It also renews an already expired key. A revoked key stays revoked until you explicitly Reactivate it. The date can be extended or shortened, but it must be a valid future time in `YYYY-MM-DDTHH:mm:ssZ` format (`Z` means UTC).

To remove the expiry date entirely:

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action SetExpiry -LicenceId '<licence UUID>' -NoExpiry
```

Use exactly one of `-ExpiresAt` or `-NoExpiry`. Changes apply on the next online validation. Running audits continue. List shows `expires_at` as a Unix timestamp; `null` means no expiry. Revocation remains available for a key without an expiry date.

### Delete a revoked key permanently

Use Revoke when you might restore access later. Delete is permanent through the administration commands: it removes the key from the live database and normal list, and the EXE will no longer recognise it. **Revoke first**, then supply the explicit confirmation switch:

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action Revoke -LicenceId '<licence UUID>'
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action Delete -LicenceId '<licence UUID>' -ConfirmDelete
```

Active keys cannot be deleted. The database archives the company label, ID, last expiry, timestamps and administration events in the private `deleted_licences` table as part of the same deletion. The archive contains no key value or key hash. If archiving fails, deletion is rolled back. Reactivate and SetExpiry cannot restore a deleted key; renewed access requires a newly issued key.

To include deleted IDs in your list:

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\Manage-LoaLicence.ps1' -Action List -IncludeDeleted
```

Old private key files, issue records, receipts and ZIPs are retained as historical files; they do not restore the deleted server record. Receipts and issue records describe their creation time, so use the server-backed List command for current status and expiry. Packaging that company again can issue a new key because the deleted one is no longer in the live list; older ZIPs containing the deleted key remain unusable for new audits.


## Test the EXE without an audit

With `LOA-Licence.key` beside the licensed EXE:

```powershell
& 'C:\Path\To\M365-LOA.exe' --licence-check
```

This checks the key but does not connect to a tenant. `--check` still checks package integrity and prerequisites only. Help/version are available without a licence. Audits and the audit-log probe require the online check. Missing, malformed, revoked, expired, unknown keys and unverified responses all prevent startup. The network timeout is 15 seconds. Check the Windows clock if signature/time verification fails.

## Connection and maintenance

Administration requires Node.js, PowerShell 7, Python 3.12 or newer for company packaging, project dependencies and your local Wrangler authentication. The EXE needs none of the administration credentials.

```powershell
Set-Location 'D:\M365-LOA-Secure-Build\licence-service'
npm ci --no-fund --no-audit
npx wrangler whoami
```

### Cloudflare access troubleshooting: error 7403

Use this checklist if package creation reports **"The given account is not valid or is not authorized to access this service [code: 7403]"**. A successful EXE key check does not prove that Wrangler can administer the database; these are separate access paths.

#### 1. Check the signed-in account

Open PowerShell 7 on the private build machine:

```powershell
Set-Location 'D:\M365-LOA-Secure-Build\licence-service'
npx wrangler whoami
```

Expected email: **your Cloudflare account email**. Expected account ID: **YOUR_CLOUDFLARE_ACCOUNT_ID**. The permissions should include **account (read)** and **d1 (write)**. Wrangler can warn about unrelated default scopes; that warning alone does not mean this service needs more permissions.

#### 2. Test database access without changing anything

```powershell
npx wrangler d1 execute loa-licences --remote --command 'SELECT 1 AS access_check;' --json
```

Look for `"success": true` and `"access_check": 1`. This query changes no records and displays no keys. If it succeeds, skip reauthorization and retry package creation in step 4.

On 7 November 2026, the earlier 7403 failure could no longer be reproduced: the account check, database query and complete package command all succeeded without changing permissions. The original cause was not established; do not assume every recurrence requires new credentials.

#### 3. Reauthorize only if access still fails

If the session has expired, the account is wrong, or the database query still fails, run:

```powershell
npx wrangler login --scopes account:read user:read workers_scripts:write d1:write workers_tail:read
```

In the browser, sign in to the account above, select that account for access and authorize Wrangler. Wait for the CLI to confirm that login succeeded, then repeat steps 1 and 2.

Wrangler automatically requests background access. Do not explicitly add `offline_access`; the installed version rejects that flag. Do not broaden permissions just to silence warnings about unrelated scopes.

#### 4. Retry the normal package command

```powershell
& 'D:\M365-LOA-Secure-Build\licence-service\New-CompanyPackage.ps1' -Company 'Example company'
```

Replace `Easi` with the intended company name. For an existing company, this reuses its unique active key. Successful output includes a ZIP path, `"files": 7` and `"nativeLicenceCheck": "passed"`. Send only the ZIP announced by a successful command; the private receipt stays on your machine.

#### 5. If it still fails

- Confirm that `licence-service/wrangler.jsonc` still names account `YOUR_CLOUDFLARE_ACCOUNT_ID`, database `loa-licences` and database ID `YOUR_D1_DATABASE_ID`. Do not replace these with a new account or database merely to clear the error.
- Check whether this shell has Cloudflare credential overrides. The command below displays variable names only. If any appear, verify whether that shell was intentionally configured to use them; an environment-supplied token may be used instead of your browser login.

```powershell
Get-ChildItem Env: | Where-Object Name -Match '^(CLOUDFLARE|CF)_(API_TOKEN|API_KEY|EMAIL|ACCOUNT_ID)$' | Select-Object -ExpandProperty Name
```

- In the Cloudflare dashboard, confirm that your user and Wrangler authorization still have access to the expected account and D1 database. Check Cloudflare service status if requests are failing despite correct access.
- Keep the exact error code, command and time for investigation. Do not share keys, tokens or the contents of Wrangler's credential file. Installing dependencies with `npm ci` is not a remedy for an account-authorization error.
- Leave the existing keys, database, `client-config.json` and signing secret in place. Do not rerun signing setup, issue replacement keys or bypass package verification to work around an administration-access failure.

The database stores SHA-256 hashes of random keys, labels, status, expiry, timestamps and an administration history. The service receives only a key and a random challenge; it never receives tenant credentials or audit reports. Validation responses are signed with a private P-256 key held in a Worker secret. Only the public verification key and service endpoint are compiled into the EXE.

Preserve `client-config.json`. Do not rerun `setup-signing.mjs` or change the signing secret as routine maintenance: rotation requires a planned transition and replacement EXEs. Back up the private project and database through your normal secure backup process. The initial private signing key was uploaded directly, without saving a plaintext copy locally.

### Restore support for the new management commands

Expiry changes use the existing database columns. Delete and `List -IncludeDeleted` require the archive table and deletion trigger installed on 7 November 2026. If restoring an older database that lacks them, apply the additive schema from this service directory:

```powershell
Set-Location 'D:\M365-LOA-Secure-Build\licence-service'
npx wrangler d1 execute loa-licences --remote --file schema-key-management.sql --yes
```

This creates missing archive support without changing existing key status or expiry. Back up the database with its history; the table and trigger belong together.


### Validation request limiting

The reviewed Worker requires a `VALIDATION_LIMITER` binding. Before deploying this version, copy the `ratelimits` section from `wrangler.example.jsonc` into your existing private `wrangler.jsonc`, preserving its account, database and other settings:

```json
"ratelimits": [
  {"name": "VALIDATION_LIMITER", "namespace_id": "1001", "simple": {"limit": 120, "period": 60}}
]
```

Use a unique namespace ID within the account if `1001` already belongs to a different limiter. The allowance is 120 structurally valid validation requests per source IP per minute at each Cloudflare location. Shared company networks share that allowance. The Worker uses Cloudflare's ingress IP header, not a supplied licence key or X-Forwarded-For value. It returns HTTP 429 with a 60-second retry hint before database/signing work when limited. Wait a minute before retrying. Missing or failing limiter configuration returns HTTP 503 and blocks new audits safely. Running audits and saved reports are unaffected.

These are approximate per-location limits, not a strict global cap or protection against distributed callers. See [Cloudflare rate-limit binding documentation](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/).

After the source change is reviewed and merged, validate the configuration from the `licence-service` directory:

```powershell
node .\node_modules\wrangler\bin\wrangler.js deploy --dry-run
```

A dry run does not update Cloudflare. Deploy only after reviewing the dry-run output and confirming that the limiter binding is present:

```powershell
node .\node_modules\wrangler\bin\wrangler.js deploy
```

This is a separate production update: pushing GitHub changes does not deploy it. Preserve the existing `SIGNING_JWK`; do not rerun signing setup. After deployment, run `M365-LOA.exe --licence-check` from an existing company package. The public health endpoint alone does not verify the limiter, database or signing key.

## Releases and limits

The existing `New-SecureRelease.ps1` command now adds the mandatory licence gate to each newly built production EXE. It runs negative checks against the production executable and records the endpoint/public key in the private base release's `RELEASE.json`. Company packaging retains that metadata in the private receipt and omits the file from the delivered ZIP. Synthetic developer test fixtures omit the check at build time and are not distributed. There is no runtime offline bypass.

The private base ZIP excludes keys. The company ZIP includes its company key and excludes service code, signing secrets and administration credentials. Use the company-packaging command for one-file delivery; issuing a standalone key is an optional separate workflow. Previously distributed files remain unchanged. Older unlicensed EXEs are not controlled by this service. Local licensing is a deterrent, not absolute protection against someone modifying a binary or building from source.

The private `private` folder is restricted to the current Windows user. Do not share the service project or this folder as a customer package. Validation uses primary database reads and no reusable offline approval cache. An internet or service outage prevents new audits until it is resolved.

## Workspace records

Historical installation and verification receipts were moved to `../docs/history/20261108-workspace/licence-service/`. Future runs of `live-check.mjs` and `live-native-check.mjs` write their evidence under `docs/verification/`. These optional checks create disposable verification keys and are not part of ordinary package creation. The obsolete finalize/recovery scripts and manual-render wrappers were removed; use `../render-maintainer-guide.py` to refresh the manual.
