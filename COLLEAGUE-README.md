# M365 License Optimization Assessment

Follow these steps to set up a customer and produce:

- License optimization heatmap (HTML)
- Customer assessment workbook (XLSX)
- Remediation plan dashboard (HTML)

**Before the first audit, complete the customer app registration, Power BI access and certificate setup below.** Use a separate folder for each customer.

## Prerequisites

Use **Windows x64 and stable PowerShell 7.7 or later**. Install PowerShell under `%ProgramFiles%\PowerShell` using the standard installer or a numbered version folder. Run `M365-LOA.exe --check` to verify the installation. Microsoft Excel does not need to be installed to generate the workbook.

1. Extract the complete ZIP into a customer folder you can write to.
2. Open **PowerShell 7** and install the required modules:

```powershell
Install-Module Microsoft.Graph.Authentication, Microsoft.Graph.Users, Microsoft.Graph.Reports, Microsoft.Graph.Identity.DirectoryManagement, ImportExcel -Scope CurrentUser
Install-Module ExchangeOnlineManagement -RequiredVersion 3.7.2 -Scope CurrentUser
```

Use the Exchange module version shown above. In PowerShell 7, change to the folder containing `M365-LOA.exe` and check the installation:

```powershell
.\M365-LOA.exe --check
```

Resolve any missing-module errors before continuing. This checks the installation; the customer permissions and certificate still need the setup below.

## Customer app registration

The customer's **Global Administrator** reviews and runs the included setup script in PowerShell 7, from the extracted package folder:

```powershell
& '.\App registration\LOA-App-Registration-Setup.ps1'
```

Follow the prompts and resolve any permissions or roles reported as incomplete, including any manual Exchange setup shown by the script. Choose **Y** when asked to create or reuse the Fabric admin API security group.

Obtain the resulting **`M365-LOA-Audit-Package` folder and PFX password** from the customer. The folder contains `LOA-Connection.json` and `M365-LOA-Audit-Cert.pfx`. Place it beside `M365-LOA.exe`.

If this customer already has a working LOA registration, use their current audit package and check that its certificate is still valid.

## Required: enable Power BI admin API access

The customer's **Fabric administrator** must complete this setup **once per customer tenant**. The app-registration script does not enable the portal setting automatically.

### 1. Check the application and security group

Open the [Microsoft Entra admin center](https://entra.microsoft.com/) in the customer tenant. The tenant must match `TenantId` in `LOA-Connection.json`.

1. Under **Entra ID > Enterprise applications > All applications**, find the LOA application. Its **Application ID** must match `ClientId` in `LOA-Connection.json`.
2. Under **Entra ID > Groups > All groups**, open **M365-LOA Fabric Admin API**, then **Members**. Confirm that the LOA enterprise application itself is a direct member.
3. If the application is missing, use **Add members** to add it. If the group is missing, create a **Security** group named **M365-LOA Fabric Admin API**, with **Membership type: Assigned**, and add the LOA enterprise application. If names are duplicated, use the enterprise application's and group's **Object IDs** to identify the correct entries.

### 2. Enable access in either admin portal

**These are two routes to the same setting. Use either one; you do not need to configure both.**

- [Power BI admin portal — Tenant settings](https://app.powerbi.com/admin-portal/tenantSettings)
- [Fabric — OneLake Govern tenant settings](https://app.fabric.microsoft.com/onelake/govern/org-config/tenant-settings)

1. Sign in as the customer's **Fabric administrator** and confirm that the selected tenant is the customer being audited.
2. Open **Tenant settings**. If needed, navigate through **Settings (gear) > Admin portal > Tenant settings**, or **OneLake catalog > Govern > Configurations > Tenant settings**, depending on the portal layout.
3. Under **Admin API settings**, expand **Service principals can access read-only admin APIs**.
4. Set it to **Enabled**, select **Specific security groups**, and add **M365-LOA Fabric Admin API**. Choose the group containing the LOA application and preserve any existing approved groups.
5. Select **Apply** and reopen the setting to confirm it saved. Check that an excluded group does not block the LOA application.
6. Allow **up to 15 minutes** for the change to take effect before starting the audit.

[Microsoft setup instructions](https://learn.microsoft.com/en-us/fabric/admin/enable-service-principal-admin-apis) · [Tenant-settings navigation and propagation](https://learn.microsoft.com/en-us/fabric/admin/about-tenant-settings)

### If the audit reports HTTP 401 or 403

If the console says **Power BI admin APIs unavailable** or **Power BI activity rightsizing skipped**, have the customer administrator recheck the tenant, application membership and saved setting above. A successful `--check` does not confirm Power BI access.

After correcting access and allowing time for the change to take effect, start a new audit as described in [Run](#run). If the Power BI warning persists, remove customer and account details from the warning and share it with internal support.

## Required: import the customer certificate before running an audit

Do this on **each auditor computer, under the Windows account that will run the audit**. Copying the PFX into the folder does not install it.

1. In **File Explorer**, open the customer's `M365-LOA-Audit-Package` folder beside `M365-LOA.exe`.
2. **Double-click `M365-LOA-Audit-Cert.pfx`** to open the **Certificate Import Wizard**.
3. Select **Current User > Next**.
4. Confirm the PFX file on **File to Import**, then select **Next**.
5. Enter the **PFX password supplied by the customer**, leave the other options at their defaults, and select **Next**.
6. Choose **Place all certificates in the following store > Browse > Personal > OK > Next**.
7. Select **Finish** and confirm that the import succeeded.

If the customer supplied a different PFX filename, open that file instead. A `.cer` file alone is insufficient. Repeat the import when the customer replaces or renews the certificate.

### Check the imported certificate in Windows

Stay signed in as the **same Windows account**. No commands are needed.

1. Open **Start**, search for **Manage user certificates**, and open it. Confirm the window shows **Certificates - Current User**.
2. Expand **Personal > Certificates**. Double-click the LOA certificate, normally named **M365-LOA-Audit-Cert** in the **Issued To** column.
3. On **General**, confirm **“You have a private key that corresponds to this certificate.”** Today's date must also be within the **Valid from** and **to** dates.
4. On **Details**, select **Thumbprint** and leave the window open.
5. In the customer's EXE folder, open `LOA-Connection.json` using **Open with > Notepad**. If it is not beside the EXE, use the file inside `M365-LOA-Audit-Package`. Compare `CertificateThumbprint` with the certificate's **Thumbprint**, ignoring spaces and uppercase/lowercase differences. If several certificates share the same name, use the one whose thumbprint matches. Close Notepad without changing the file.

**Ready to run:** the matching certificate is in **Current User > Personal**, has a private key and is within its validity dates.

If the certificate or private key is missing, repeat the PFX import under the correct Windows account. If it is expired, not yet valid or does not match, obtain the correct customer PFX and connection file.

The setup script's self-signed certificate may show an untrusted-issuer message. For the matching certificate, this alone does not mean the import failed; use the checks above. It does not need to be added to **Trusted Root Certification Authorities** for LOA.

## Run

Sign in to Windows as the account used for the certificate import. In **File Explorer**, open the customer's extracted LOA folder and **double-click `M365-LOA.exe`**.

A console window opens and the normal **90-day audit starts automatically**. You do not need to open PowerShell or type a run command. PowerShell 7 and the modules from [Prerequisites](#prerequisites) must already be installed.

- Confirm that the **connected tenant** shown in the console is the intended customer. If it is wrong, stop with **Ctrl+C** and obtain the correct customer connection package before restarting.
- Leave the window open until the audit completes. The console shows audit stages and report downloads; during longer operations, an elapsed-time message appears every **3 minutes**.
- Audit-log collection normally waits for results for **up to 90 minutes** and finishes earlier when the searches are complete; a request already in progress can take longer. Allow it to finish and review any warnings about incomplete collection.
- Follow any action requested by a warning or error. If you need help, contact internal support. Share only the relevant message or log excerpt after removing customer and account details.

The console window **stays open after the audit finishes or reports an error**, so you can read the messages and report location. When you are done, close it with the **X**, or press **Enter** at **“Press Enter to close this window.”**

<!-- review-run -->
### Optional private review

To collect questions, start a new audit from PowerShell 7 in the extracted folder. Choose a restricted folder on a fixed local drive, outside synced folders and report directories. Double-clicking leaves review off.

~~~powershell
.\M365-LOA.exe -ConsultantReviewRoot "D:\Private reviews"
~~~

Keep the exact private run folder printed by this audit. See [Open the reports](#open-the-reports) for the next steps.
<!-- end-review-run -->

### Optional: change the audit-log wait limit

The default is **90 minutes**. To use a shorter wait, for example **30 minutes**, start a new audit with an explicit limit. Open **PowerShell 7**, change to the customer's folder containing `M365-LOA.exe`, and run:

```powershell
.\M365-LOA.exe -AuditLogWaitMinutes 30
```

This starts a new audit with the normal **90-day reporting period** and allows the audit-log collection stage up to **30 minutes**. It does not extend an audit that is already running. Double-clicking the EXE continues to use the default **90-minute** limit.

`-AuditLogWaitMinutes` accepts a whole number from **1 to 180**. The limit applies to the audit-log collection stage, not the entire audit. No new audit-log request starts after the limit; a request already in progress can finish later. A longer wait does not guarantee complete collection, so review any warnings before sharing the reports.

## Open the reports

At completion, the console prints **Reports saved to:** followed by the folder to open. You can also find the reports in **File Explorer**: open `output` beside `M365-LOA.exe`, then the latest run's folder, then `deliverables`:

```text
output/<timestamp>_<run-id>/deliverables/
```

Open these three files:

- **`M365_OptimizationHeatmap_<timestamp>.html`** — open in a browser.
- **`M365_LicenseAssessment_<timestamp>.xlsx`** — open in Excel or a compatible spreadsheet application.
- **`M365_RemediationPlan_<timestamp>.html`** — open in a browser.

### Review findings before sharing

1. **Check the run.** Confirm the customer and reporting period. Open all three files from the same run and check the console for collection warnings. If collection or report generation failed, resolve the issue and rerun the audit.
2. **Investigate findings marked Review.** Read the account assessment and check what evidence is missing. For example, an account with no recorded calls may still need its phone number for incoming calls. Ask the service owner before recommending removal.
3. **Record what you verified.** Keep dated evidence and consultant notes in a private location. If several accounts share a finding, check which accounts the answer covers. Keep any remaining uncertainty visible when discussing the recommendation.
4. **Check the financial impact.** If the evidence could change a saving or compliance cost, reconcile the amount before presenting it to the customer. Editing the assessment workbook does not update the HTML reports.

Keep the `working` folder, run log and private review notes internal. Share only the three reports from the `deliverables` folder for the version you have checked.

<!-- review-reports -->
### Check the private workbook

If you ran the audit with private review enabled, use the private workbook below to record answers. Only Apply generates updated reports. Wait for it to succeed and check the new version before sharing it.

Keep the original reports in `output\<timestamp>_<run-id>\deliverables`. Use the private run folder printed by the audit in place of `D:\Private reviews\run-001` below. This is an example. Never derive the folder from the audit timestamp.

Open the private review workbook `ConsultantReview.xlsx` in Excel. The customer LicenseAssessment workbook is for delivery only. In **Review queue**, read the known facts and affected findings. Enter the **Answer**, **Verified date**, **Source category** and **Source reference**, or leave the question open. If the evidence conflicts with the assessment, select the dispute option under **Disposition**. Save and close Excel. Saving alone changes no reports.

### Validate the answers

From the same extracted folder, optionally check the answers before publishing. Validation writes no reports. Both review commands use the original local evidence without connecting to Microsoft 365.

~~~powershell
.\M365-LOA.exe --validate-review -ConsultantReviewFolder "D:\Private reviews\run-001"
~~~

| Result | Next step |
| --- | --- |
| No questions | Keep the originals. Check collection warnings even when there are no eligible questions. |
| Incomplete evidence | Leave unsupported answers open. Outstanding caveats remain in the reports. |
| Locked workbook | Close Excel and retry validation. |
| Incompatible run | Check the exact private folder and use the matching release. Keep the original archive intact. |
| Licence unavailable | Check the key and internet access, then retry. |
| Reconciliation blocked | Check conflicting evidence and totals with the audit owner. Correct the answers and validate again. A blocked run publishes nothing. |

### Apply once and share the new reports

When ready, explicitly run Apply once. Choose a separate, unsynced destination on the same drive as the private run. Keep using that destination for revisions.

~~~powershell
.\M365-LOA.exe --apply-review -ConsultantReviewFolder "D:\Private reviews\run-001" -Destination "D:\Reviewed reports"
~~~

For a correction after publication, update the private workbook, save and close it, then validate again. Append `-SupersedeRevision 1 -CorrectionReason "Updated evidence"` to Apply, replacing 1 with the current revision. Use a short non-sensitive reason because commands can remain in shell history.

After successful Apply, share only the three files named above from the printed new folder `<Destination>\<version>\deliverables`. Check the heatmap, customer assessment and remediation plan together. Keep the originals. Never send the private folder, workbook, notes, receipts, working files or an entire run directory. Restrict access to the private records and delete them when the agreed retention period ends.
<!-- end-review-reports -->

The existing `LICENSE` terms apply.
