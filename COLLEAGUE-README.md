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

<!-- review-run -->
### Start a new assessment

Double-click **`M365-LOA.exe`** in the extracted customer folder. Type **1** for **Start new assessment** and press **Enter**. LOA creates the three customer reports. When there are questions to check, it also prepares a private workbook. You can decide later whether to use it.

- **First time on this PC?** Choose **3** to check the installation. After the check, close the window and open the EXE again.
- **No private review needed?** Choose **4** to run without a workbook.
- **Already completed an assessment?** Choose **2** to continue. See [Consultant review](#consultant-review).

Use the Windows account that imported the certificate. Keep one extracted folder per customer. Keep the folder and customer connection file in place so LOA can find your reviews again.

For automation, pass an explicit argument such as `-OutputProfile Secure` to skip the menu and workbook. To change the wait limit, see `M365-LOA.exe --help`.
<!-- end-review-run -->
<!-- review-legacy -->
Sign in to Windows as the account used for the certificate import. In **File Explorer**, open the customer's extracted LOA folder and **double-click `M365-LOA.exe`**.

A console window opens and the normal **90-day audit starts automatically**. You do not need to open PowerShell or type a run command. PowerShell 7 and the modules from [Prerequisites](#prerequisites) must already be installed.
<!-- end-review-legacy -->

### While the assessment runs

The assessment covers **90 days**. Confirm that the connected tenant is the intended customer. If it is wrong, stop with **Ctrl+C** and obtain the correct customer connection package.

Leave the window open. During longer operations, the console shows progress every **3 minutes**. Audit-log collection waits up to **90 minutes** and finishes earlier when searches complete. A request already in progress can take longer. Check collection warnings and ask internal support for help if needed. Remove customer and account details from any log excerpt you share.

When the assessment finishes, note the folders printed in the console before pressing **Enter** to close the window.

<!-- review-legacy-wait -->
### Optional shorter audit-log wait

To start a new audit with a 30-minute wait, open PowerShell 7 in the extracted folder and run the following command.

~~~powershell
.\M365-LOA.exe -AuditLogWaitMinutes 30
~~~

Choose a whole number from 1 to 180 minutes. This setting applies only to audit-log collection for that run.
<!-- end-review-legacy-wait -->

<!-- review-reports -->
## Consultant review

**Ready to share the original reports?** Skip this step and go to [Customer reports](#open-the-reports). Use review when you have additional evidence to record.

### 1. Complete the private workbook

Look for **Private consultant workbook** in the console. Open **`ConsultantReview.xlsx`** at that location. Keep it on this PC. Use the **Review queue** sheet. For each question you can verify, fill in **Answer**, **Verified date**, **Source category** and **Source reference**. Leave uncertain answers open. If the evidence contradicts the assessment, use the dispute option under **Disposition**.

For example, ask the telephone administrator whether an external provider handles calls for an account. Record the answer and how you verified it. This clarifies routing. Other telephone requirements still need checking.

**Save the workbook and close Excel.** Saving alone leaves the reports unchanged.

### 2. Check your answers

Double-click the same EXE with the same Windows account. Choose **2** for **Continue an existing review**. Match the date and folder ID to your original assessment, then enter its number. LOA checks the answers automatically using the saved evidence. This step requires internet access for the licence check and makes no connection to the customer tenant.

### 3. Generate updated reports

Check the results and any open questions. Enter **Y** to generate updated reports, or press **Enter** to cancel. To correct a previously confirmed answer, choose **C**, enter the current revision and a brief reason without customer details, then confirm with **Y**.

| What you see | What to do |
| --- | --- |
| No questions or no changes | Check the original or last published reports for collection warnings. |
| No workbook or review listed | Check the Windows account, extracted folder and original run messages. Contact internal support if the workbook was unavailable. |
| Validation failed | Close Excel and retry with the matching package. For an interrupted update, keep the files intact and contact internal support. |
| Conflicting or restricted evidence | Stop and consult the assessment owner before sharing. |
| Updated reports published | Open the new folder printed in the console. The original reports are preserved. |

Keep the folder paths printed by LOA. Paste a path into the File Explorer address bar to reopen it. Never send the private folder, workbook, notes, receipts or working files. Keep them restricted and follow the agreed retention period.
<!-- end-review-reports -->

## Open the reports

**Share only the three files from one checked version.**

<!-- review-published -->
If you generated updated reports, use the new folder printed after publication. Keep the originals.
<!-- end-review-published -->

The original reports are beside the EXE under the following path.

```text
output/<timestamp>_<run-id>/deliverables/
```

Open these three files:

- **`M365_OptimizationHeatmap_<timestamp>.html`** — open in a browser.
- **`M365_LicenseAssessment_<timestamp>.xlsx`** — open in Excel or a compatible spreadsheet application.
- **`M365_RemediationPlan_<timestamp>.html`** — open in a browser.

### Before sharing

Check the customer, reporting period and collection warnings. Open all three reports together. For findings marked **Review**, check the missing evidence with the service owner. Keep dated notes private and flag unanswered questions. Reconcile savings and costs with the assessment owner. Editing the customer Excel file does not update the HTML reports. Keep the working folder and run log internal.

The existing `LICENSE` terms apply.
