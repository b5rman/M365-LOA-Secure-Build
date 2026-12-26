// Developed entirely by Bruno Vijverman.
// Packaging deterrent only: an authorised local user can recover code during execution.
using System.Diagnostics;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

[assembly: SupportedOSPlatform("windows")]

internal static partial class Program
{
    private static readonly byte[] Aad = Encoding.UTF8.GetBytes("M365-LOA-Package-v1");
    private static volatile bool cancelled;

    // Implemented by pack.py only for a verified review-capable runtime.
    static partial void EnableReview(ref bool enabled);
    private sealed record ReviewRequest(string Operation, string Folder, string? Destination,
                                        int? SupersedeRevision, string? CorrectionReason);

    private static ReviewRequest? ParseReview(string[] args, bool enabled, bool probe)
    {
        bool apply = args.FirstOrDefault() == "--apply-review";
        if (!apply && args.FirstOrDefault() != "--validate-review")
        {
            if (args.Contains("-ConsultantReviewRoot", StringComparer.OrdinalIgnoreCase))
            {
                string? profile = Environment.GetEnvironmentVariable("LOA_OUTPUT_PROFILE");
                if (!string.IsNullOrEmpty(profile) && !profile.Equals("Secure", StringComparison.OrdinalIgnoreCase))
                    throw new ArgumentException("Consultant review requires the Secure output profile.");
                for (int i = 0; i < args.Length; i++)
                    if (args[i].Equals("-OutputProfile", StringComparison.OrdinalIgnoreCase) &&
                        (i + 1 == args.Length || !args[i + 1].Equals("Secure", StringComparison.OrdinalIgnoreCase)))
                        throw new ArgumentException("Consultant review requires the Secure output profile.");
            }
            foreach (string arg in args.Skip(probe ? 1 : 0))
            {
                if (arg is "--apply-review" or "--validate-review" ||
                    arg.Equals("-ConsultantReviewFolder", StringComparison.OrdinalIgnoreCase) ||
                    ((probe || !enabled) && arg.Equals("-ConsultantReviewRoot", StringComparison.OrdinalIgnoreCase)))
                    throw new ArgumentException("Unsupported review command or mixed launcher options.");
            }
            return null;
        }
        if (!enabled) throw new ArgumentException("This version does not support review.");
        var options = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        for (int i = 1; i < args.Length; i += 2)
        {
            string key = args[i].ToLowerInvariant();
            if ((key != "-consultantreviewfolder" &&
                 !(apply && key is "-destination" or "-supersederevision" or "-correctionreason")) ||
                i + 1 >= args.Length || string.IsNullOrWhiteSpace(args[i + 1]) ||
                args[i + 1].StartsWith('-') || !options.TryAdd(key, args[i + 1]))
                throw new ArgumentException("Invalid review options. Run M365-LOA.exe --help.");
        }
        if (!options.TryGetValue("-consultantreviewfolder", out string? folder) ||
            apply != options.ContainsKey("-destination"))
            throw new ArgumentException("Missing review path. Run M365-LOA.exe --help.");
        int? revision = null;
        string? reason = options.GetValueOrDefault("-correctionreason");
        if (options.TryGetValue("-supersederevision", out string? number) || reason != null)
        {
            if (reason == null || !int.TryParse(number, out int parsed) || parsed < 1)
                throw new ArgumentException("Supply both a positive revision and a correction reason.");
            revision = parsed;
        }
        return new(apply ? "Apply" : "Validate", folder, options.GetValueOrDefault("-destination"), revision, reason);
    }

    private static string? Prompt(string message)
    {
        Console.Write(message);
        string? value = Console.ReadLine()?.Trim();
        if (cancelled) throw new OperationCanceledException();
        return value;
    }

    private static string DefaultReviewRoot(string? config)
    {
        if (config == null || !File.Exists(config))
            throw new IOException("Keep the original customer connection package beside the EXE to use the review menu.");
        Guid? tenant = null;
        using (var stream = File.OpenRead(config))
        {
            if (stream.Length > 1024 * 1024) throw new InvalidDataException("Unexpected connection file size.");
            using var reader = new StreamReader(stream, Encoding.UTF8, detectEncodingFromByteOrderMarks: true);
            using var document = JsonDocument.Parse(reader.ReadToEnd());
            if (document.RootElement.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("Expected a customer connection object.");
            foreach (var field in document.RootElement.EnumerateObject())
            {
                if (!field.Name.Equals("TenantId", StringComparison.OrdinalIgnoreCase)) continue;
                if (tenant != null || field.Value.ValueKind != JsonValueKind.String ||
                    !field.Value.TryGetGuid(out Guid id) || id == Guid.Empty)
                    throw new InvalidDataException("Check the tenant ID in the customer connection package.");
                tenant = id;
            }
        }
        if (tenant == null) throw new InvalidDataException("Missing tenant ID in the customer connection package.");
        return ReviewStorage(tenant.Value);
    }

    private static string ReviewStorage(Guid tenant)
    {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (!Path.IsPathFullyQualified(local) || !Path.IsPathFullyQualified(AppContext.BaseDirectory))
            throw new IOException("Windows local storage is unavailable. Use a local Windows profile.");
        // Scope the queue to the tenant and extracted folder. LOA enforces the
        // fixed-drive, unsynced-path and private ACL checks when capturing a run.
        string install = Path.GetFullPath(AppContext.BaseDirectory).ToUpperInvariant();
        string id = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(install + "|" + tenant.ToString("N"))))[..16];
        if (new DriveInfo(local).DriveType != DriveType.Fixed)
            throw new IOException("Private reviews require a fixed local drive. Choose 4 to run without review.");
        return Path.Combine(local, "M365-LOA-Reviews-" + id);
    }

    private static int ReviewMenu(Func<string> getRoot, Func<string[], int> run)
    {
        Console.WriteLine("M365 License Optimization Assessment\n");
        Console.WriteLine("  1  Start new assessment (reports and private review workbook)");
        Console.WriteLine("  2  Continue an existing review");
        Console.WriteLine("  3  Check installation");
        Console.WriteLine("  4  Start assessment without a review workbook");
        Console.WriteLine("  Q  Exit\n");
        while (true)
        {
            string? choice = Prompt("Choose 1, 2, 3, 4 or Q: ")?.ToUpperInvariant();
            try
            {
                switch (choice)
                {
                    case "1":
                        string root = getRoot();
                        Console.WriteLine("Private reviews for this package: " + root);
                        Console.WriteLine("Keep the private folder shown at completion. Share only the three customer reports.");
                        return run(["-ConsultantReviewRoot", root]);
                    case "2": return ContinueReview(getRoot, run);
                    case "3": return run(["--check"]);
                    case "4": return run(["-OutputProfile", "Secure"]);
                    case null: case "Q": return 0;
                }
            }
            catch (Exception ex) when (ex is IOException or InvalidDataException or UnauthorizedAccessException or JsonException)
            {
                Console.Error.WriteLine("Check the original connection file and local review storage. Choose again or press Q to exit.");
            }
        }
    }

    private static int ContinueReview(Func<string> getRoot, Func<string[], int> run)
    {
        string root = getRoot();
        for (DirectoryInfo? dir = new(root); dir != null; dir = dir.Parent)
            if (dir.Exists && (dir.Attributes & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Linked review folders are unsupported.");
        var folders = new DirectoryInfo(root);
        var runs = folders.Exists ? folders.EnumerateDirectories()
            .Where(d => (d.Attributes & FileAttributes.ReparsePoint) == 0 &&
                        d.Name.Length == 32 && d.Name.All(char.IsAsciiHexDigitLower) &&
                        File.Exists(Path.Combine(d.FullName, "ConsultantReview.xlsx")))
            .OrderByDescending(d => d.CreationTimeUtc).ToArray() : Array.Empty<DirectoryInfo>();
        if (runs.Length == 0)
        {
            Console.WriteLine("No private workbooks found. Use the same Windows account and extracted folder as the original assessment.");
            return 0;
        }
        Console.WriteLine("Match the date and folder ID to your assessment. Save and close Excel first.");
        for (int i = 0; i < runs.Length; i++)
            Console.WriteLine($"  {i + 1}  {runs[i].CreationTime:yyyy-MM-dd HH:mm}  {runs[i].Name}");
        string? choice = Prompt("Review number (Enter to cancel): ");
        if (!int.TryParse(choice, out int index) || index < 1 || index > runs.Length)
        {
            Console.WriteLine("No review selected.");
            return 0;
        }
        var selected = runs[index - 1];
        string folder = selected.FullName;
        string destination = root + "-reviewed-" + selected.Name;
        Console.WriteLine("Checking " + Path.Combine(folder, "ConsultantReview.xlsx"));
        int validation = run(["--validate-review", "-ConsultantReviewFolder", folder]);
        if (validation == 130) return validation;
        if (validation != 0)
        {
            Console.WriteLine(validation == 2
                ? "Check restricted or conflicting evidence with the assessment owner before sharing reports."
                : "Close Excel and check the workbook and matching package. For an interrupted update, contact internal support.");
            Console.WriteLine("No updated reports were requested.");
            return validation;
        }

        string[] apply = ["--apply-review", "-ConsultantReviewFolder", folder, "-Destination", destination];
        Console.WriteLine("Updated reports go to " + destination);
        string? answer = Prompt("Generate updated reports? Y = yes, C = correct a previous answer, Enter = cancel: ");
        if (string.Equals(answer, "C", StringComparison.OrdinalIgnoreCase))
        {
            string? number = Prompt("Current revision shown above: ");
            string? reason = Prompt("Brief reason (no customer details): ");
            if (!int.TryParse(number, out int revision) || revision < 1 || reason is not { Length: >= 3 and <= 500 } || reason.StartsWith('-'))
            {
                Console.WriteLine("Use a positive revision and a reason of 3 to 500 characters without a leading dash.");
                return 1;
            }
            apply = [.. apply, "-SupersedeRevision", number, "-CorrectionReason", reason];
            answer = Prompt("Publish this correction? Y = yes, Enter = cancel: ");
        }
        if (!string.Equals(answer, "Y", StringComparison.OrdinalIgnoreCase))
        {
            Console.WriteLine("Cancelled. No reports changed.");
            return 0;
        }
        if (root != getRoot()) throw new IOException("Customer changed. Reopen the original package.");
        int status = run(apply);
        if (status != 0 && status != 130)
            Console.WriteLine("Check the result before sharing. For a previous confirmed answer use C. For an interrupted update contact internal support.");
        return status;
    }

    public static int Main(string[] args)
    {
        // Capture ownership before PowerShell joins the console.
        bool keepConsoleOpen = args.Length == 0 && Environment.UserInteractive && OwnsConsole();
        Console.CancelKeyPress += (_, e) => { cancelled = true; e.Cancel = true; };
        try
        {
            bool enabled = false;
            EnableReview(ref enabled);
            if (enabled && keepConsoleOpen)
            {
                string QueueRoot() => DefaultReviewRoot(SelectConnection(AppContext.BaseDirectory, Directory.GetCurrentDirectory()));
                return ReviewMenu(QueueRoot, command => Execute(command,
                    command[0] == "-ConsultantReviewRoot" ? command[1] : null));
            }
            return Execute(args, null);
        }
        catch (OperationCanceledException) { return 130; }
        catch (Exception ex)
        {
            Console.Error.WriteLine("LOA menu: " + ex.Message);
            return 1;
        }
        finally
        {
            if (keepConsoleOpen)
            {
                try
                {
                    Console.WriteLine("\nPress Enter to close this window.");
                    Console.ReadLine();
                }
                catch (Exception ex) when (ex is IOException or InvalidOperationException or ObjectDisposedException) { }
            }
        }
    }

    private static int Execute(string[] args, string? expectedRoot)
    {
        string? runtime = null;
        string? runtimeParent = null;
        int exitCode = 1;
        try
        {
            bool reviewEnabled = false;
            EnableReview(ref reviewEnabled);
            if (args.Length == 1 && args[0] is "--help" or "-h" or "-?")
            {
                Console.WriteLine("M365 LOA - Secure edition (Windows x64)");
                Console.WriteLine("Usage: M365-LOA.exe [audit parameters]");
                Console.WriteLine("Example: M365-LOA.exe -ReportPeriod D90 -OutputFolder C:\\LOA\\Customer");
                Console.WriteLine("Outputs: heatmap HTML, customer Excel and remediation HTML.");
                if (reviewEnabled)
                {
                    Console.WriteLine("Double-click the EXE for the assessment and review menu.");
                    Console.WriteLine("Unattended assessment without review: M365-LOA.exe -OutputProfile Secure");
                    Console.WriteLine("Optional audit-log wait: -AuditLogWaitMinutes 1..180 (default 90)");
                    Console.WriteLine("Audit with private review: -ConsultantReviewRoot <path>");
                    Console.WriteLine("--validate-review -ConsultantReviewFolder <path>");
                    Console.WriteLine("--apply-review -ConsultantReviewFolder <path> -Destination <path> [-SupersedeRevision <int> -CorrectionReason <text>]");
                }
                Console.WriteLine("--check             Verify package and installed prerequisites; no tenant connection.");
                Console.WriteLine("--version           Print this distribution version.");
                Console.WriteLine("--audit-log-probe    Run the operational audit-log probe; pass -Days / -WaitMinutes.");
                Console.WriteLine("Put LOA-Connection.json (or M365-LOA-Audit-Package) beside the EXE or in the current directory.");
                Console.WriteLine("Stable PowerShell 7.7 or later and the audit's PowerShell modules must be installed. See README.md.");
                return 0;
            }
            if (args.Length == 1 && args[0] == "--version")
            {
                Console.WriteLine("M365 LOA Secure edition 2026.11.06 (Windows x64)");
                return 0;
            }

            bool check = args.Length == 1 && args[0] == "--check";
            bool probe = args.Length > 0 && args[0] == "--audit-log-probe";
            ReviewRequest? review = ParseReview(args, reviewEnabled, probe);
            if (review == null && args.Length > 0 && args[0].StartsWith("--", StringComparison.Ordinal) && !check && !probe)
                throw new ArgumentException("Unknown launcher option. Run M365-LOA.exe --help.");
            string pwsh = FindPowerShell();
            string install = Path.GetFullPath(AppContext.BaseDirectory);
            string caller = Directory.GetCurrentDirectory();
            using MemoryStream plaintext = DecryptPayload();
            using ZipArchive archive = new(plaintext, ZipArchiveMode.Read, leaveOpen: true);
            ValidateArchive(archive);
            if (cancelled) throw new OperationCanceledException();
            if (check)
            {
                Console.WriteLine($"Package integrity: OK ({archive.Entries.Count} runtime files)");
                return CheckPrerequisites(pwsh, caller);
            }

            runtimeParent = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "M365-LOA-Secure", "Runtime");
            Directory.CreateDirectory(runtimeParent);
            runtime = Path.Combine(runtimeParent, "run-" + Guid.NewGuid().ToString("N"));
            CreatePrivateDirectory(runtime);
            ExtractArchive(archive, runtime);
            if (review == null) CopyExternalInputs(install, caller, runtime);
            if (expectedRoot != null && expectedRoot != DefaultReviewRoot(Path.Combine(runtime, "LOA-Connection.json")))
                throw new IOException("Customer changed. Reopen the original package.");
            CopyPricingInput(install, runtime);

            string entry = review != null ? "Review" : probe ? "tools/Invoke-AuditLogProbe.ps1" : "Invoke-M365LOA.ps1";
            ProcessStartInfo start = new(pwsh)
            {
                UseShellExecute = false,
                WorkingDirectory = caller,
                RedirectStandardInput = true
            };
            start.ArgumentList.Add("-NoLogo");
            start.ArgumentList.Add("-NoProfile");
            start.ArgumentList.Add("-OutputFormat");
            start.ArgumentList.Add("Text");
            start.ArgumentList.Add("-EncodedCommand");
            using (Stream bootstrap = Assembly.GetExecutingAssembly().GetManifestResourceStream("Loa.Bootstrap")
                ?? throw new InvalidDataException("The memory bootstrap is missing."))
            using (var bootstrapReader = new StreamReader(bootstrap, Encoding.UTF8))
                start.ArgumentList.Add(Convert.ToBase64String(Encoding.Unicode.GetBytes(bootstrapReader.ReadToEnd())));
            start.Environment["LOA_DISTRIBUTION_ROOT"] = install;
            if (cancelled) throw new OperationCanceledException();
            using Process child = Process.Start(start) ?? throw new IOException("PowerShell could not be started.");
            byte[] launchMetadata;
            using (var metadataStream = new MemoryStream())
            {
                using (var metadataWriter = new Utf8JsonWriter(metadataStream))
                {
                    metadataWriter.WriteStartObject();
                    metadataWriter.WriteString("RuntimeRoot", runtime);
                    metadataWriter.WriteString("Entry", entry);
                    metadataWriter.WriteNumber("ReviewVersion", reviewEnabled ? 1 : 0);
                    if (review != null)
                    {
                        metadataWriter.WriteStartObject("Review");
                        metadataWriter.WriteString("Operation", review.Operation);
                        metadataWriter.WriteString("ConsultantReviewFolder", review.Folder);
                        if (review.Destination != null) metadataWriter.WriteString("Destination", review.Destination);
                        if (review.SupersedeRevision is int revision)
                        {
                            metadataWriter.WriteNumber("SupersedeRevision", revision);
                            metadataWriter.WriteString("CorrectionReason", review.CorrectionReason);
                        }
                        metadataWriter.WriteEndObject();
                    }
                    metadataWriter.WriteStartArray("Arguments");
                    if (review == null) foreach (string arg in probe ? args.Skip(1) : args) metadataWriter.WriteStringValue(arg);
                    metadataWriter.WriteEndArray();
                    metadataWriter.WriteEndObject();
                }
                launchMetadata = metadataStream.ToArray();
            }
            // Only an inherited anonymous stdin pipe carries the audit package.
            // Command-line arguments contain the generic bootstrap, never audit source or keys.
            Task transfer = Task.Run(() =>
            {
                using var writer = new BinaryWriter(child.StandardInput.BaseStream, Encoding.UTF8);
                writer.Write(launchMetadata.Length);
                writer.Write(launchMetadata);
                writer.Write(checked((int)plaintext.Length));
                plaintext.Position = 0;
                plaintext.CopyTo(writer.BaseStream);
            });
            // Both processes receive console Ctrl+C. Keep the launcher alive until PowerShell exits,
            // so source files are not deleted while the audit is still unwinding.
            // Keep feedback alive even while PowerShell is inside a synchronous
            // SDK call. This reports process liveness, not collection completeness.
            var auditTimer = Stopwatch.StartNew();
            var nextUpdate = TimeSpan.FromMinutes(3);
            while (!child.WaitForExit(1000))
            {
                if (review == null && !probe && !cancelled && auditTimer.Elapsed >= nextUpdate)
                {
                    TimeSpan elapsed = auditTimer.Elapsed;
                    string elapsedText = $"{(int)elapsed.TotalHours:00}:{elapsed.Minutes:00}:{elapsed.Seconds:00}";
                    try
                    {
                        Console.WriteLine($"  Still running (elapsed {elapsedText}) - waiting for the current operation to finish ...");
                    }
                    catch (Exception ex) when (ex is IOException or ObjectDisposedException)
                    {
                        // A closed output stream must not interrupt the audit or
                        // clean up its runtime while the child is still running.
                    }
                    nextUpdate = auditTimer.Elapsed + TimeSpan.FromMinutes(3);
                }
            }
            try { transfer.GetAwaiter().GetResult(); }
            catch (IOException) when (cancelled || child.ExitCode != 0) { }
            exitCode = cancelled ? 130 : child.ExitCode;
        }
        catch (OperationCanceledException)
        {
            exitCode = 130;
            Console.Error.WriteLine("LOA startup cancelled; the audit was not started.");
        }
        catch (CryptographicException)
        {
            Console.Error.WriteLine("LOA package integrity check failed. Obtain a fresh distribution from the maintainer.");
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("LOA launcher: " + ex.Message);
        }
        finally
        {
            if (runtime != null && runtimeParent != null)
            {
                try { DeleteRuntime(runtime, runtimeParent); }
                catch (Exception ex)
                {
                    Console.Error.WriteLine($"LOA cleanup could not remove {runtime}: {ex.Message}");
                    Console.Error.WriteLine("After the audit has stopped, remove that temporary runtime folder manually.");
                    if (exitCode == 0) exitCode = 1;
                }
            }
        }
        return exitCode;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern uint GetConsoleProcessList(out uint processId, uint count);

    private static bool OwnsConsole()
    {
        if (Console.IsInputRedirected || Console.IsOutputRedirected || Console.IsErrorRedirected)
            return false;
        return GetConsoleProcessList(out uint processId, 1) == 1 && processId == (uint)Environment.ProcessId;
    }

    private static string FindPowerShell()
    {
        string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "PowerShell");
        return SelectPowerShell(root, ProbePowerShell);
    }

    private const string PowerShellProbe = "if (-not $PSVersionTable.PSVersion.PreReleaseLabel -and $PSVersionTable.PSVersion -ge [version]'7.7') { exit 77 }; exit 1";

    private static string SelectPowerShell(string root, Func<string, int, bool> probe)
    {
        if (Directory.Exists(root))
        {
            // Probe machine installations only. Prefer the normal MSI location when suitable.
            var timer = Stopwatch.StartNew();
            var folders = Directory.EnumerateDirectories(root)
                .Where(path => Regex.IsMatch(Path.GetFileName(path), @"\A[0-9]+(?:\.[0-9]+)*\z"))
                .OrderBy(path => Path.GetFileName(path) switch { "7" => 0, "7.7" => 1, _ => 2 })
                .ThenBy(path => path, StringComparer.OrdinalIgnoreCase);
            foreach (string folder in folders)
            {
                string path = Path.Combine(folder, "pwsh.exe");
                if (!File.Exists(path)) continue;
                int remaining = 30000 - (int)timer.ElapsedMilliseconds;
                if (remaining <= 0) break;
                if (probe(path, Math.Min(10000, remaining))) return path;
            }
        }
        throw new FileNotFoundException($"Install stable PowerShell 7.7 or later under {root}, then retry.");
    }

    private static bool ProbePowerShell(string path, int timeout)
    {
        var start = new ProcessStartInfo(path) { UseShellExecute = false, CreateNoWindow = true };
        foreach (var argument in new[] { "-NoProfile", "-NonInteractive", "-Command", PowerShellProbe })
            start.ArgumentList.Add(argument);
        try
        {
            using var child = Process.Start(start);
            if (child is null) return false;
            if (!child.WaitForExit(timeout))
            {
                child.Kill(entireProcessTree: true);
                return false;
            }
            return child.ExitCode == 77;
        }
        catch (Exception ex) when (ex is System.ComponentModel.Win32Exception or InvalidOperationException or IOException)
        {
            return false;
        }
    }

    private static MemoryStream DecryptPayload()
    {
        using Stream input = Assembly.GetExecutingAssembly().GetManifestResourceStream("Loa.Payload")
            ?? throw new InvalidDataException("The embedded audit package is missing.");
        using var encrypted = new MemoryStream();
        input.CopyTo(encrypted);
        byte[] bytes = encrypted.ToArray();
        if (bytes.Length < 32 || !bytes.AsSpan(0, 4).SequenceEqual("LOA1"u8))
            throw new CryptographicException();
        byte[] clear = new byte[bytes.Length - 32];
        using var aes = new AesGcm(BuildInfo.Key, 16);
        aes.Decrypt(bytes.AsSpan(4, 12), bytes.AsSpan(32), bytes.AsSpan(16, 16), clear, Aad);
        return new MemoryStream(clear, writable: false);
    }

    private static void ValidateArchive(ZipArchive archive)
    {
        if (archive.Entries.Count != BuildInfo.FileCount)
            throw new InvalidDataException("The audit package file count is invalid.");
        var paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        long total = 0;
        foreach (var entry in archive.Entries)
        {
            string path = entry.FullName.Replace('\\', '/');
            if (path.Length == 0 || path.StartsWith('/') || path.Contains(':') ||
                path.Split('/').Any(segment => segment is "" or "." or "..") || !paths.Add(path))
                throw new InvalidDataException("The audit package contains an invalid path.");
            total = checked(total + entry.Length);
            if (total > 128L * 1024 * 1024) throw new InvalidDataException("The audit package is too large.");
        }
        if (!paths.Contains("Invoke-M365LOA.ps1")) throw new InvalidDataException("The audit entry point is missing.");
    }

    private static void CreatePrivateDirectory(string path)
    {
        var user = WindowsIdentity.GetCurrent().User ?? throw new IOException("Cannot determine the current Windows user.");
        var security = new DirectorySecurity();
        security.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
        security.AddAccessRule(new FileSystemAccessRule(user, FileSystemRights.FullControl,
            InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit, PropagationFlags.None, AccessControlType.Allow));
        security.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null), FileSystemRights.FullControl,
            InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit, PropagationFlags.None, AccessControlType.Allow));
        FileSystemAclExtensions.CreateDirectory(security, path);
    }

    private static void ExtractArchive(ZipArchive archive, string root)
    {
        string prefix = Path.GetFullPath(root) + Path.DirectorySeparatorChar;
        foreach (var entry in archive.Entries)
        {
            // The only extracted package entries are reference data. All proprietary
            // scripts, including the loader, stay in the authenticated memory package.
            if (entry.FullName is not ("data/M365SkuPricing.csv" or "data/M365SkuData.json"
                or "data/LOA_RulePack_M365.json" or "remediation/RemediationActions.json")) continue;
            string destination = Path.GetFullPath(Path.Combine(root, entry.FullName));
            if (!destination.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("The audit package contains an escaping path.");
            Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
            using Stream input = entry.Open();
            using FileStream output = new(destination, FileMode.CreateNew, FileAccess.Write, FileShare.None);
            input.CopyTo(output);
        }
    }

    private static string? SelectConnection(string install, string caller)
    {
        string[] configs = {
            Path.Combine(install, "LOA-Connection.json"), Path.Combine(caller, "LOA-Connection.json"),
            Path.Combine(install, "M365-LOA-Audit-Package", "LOA-Connection.json"),
            Path.Combine(caller, "M365-LOA-Audit-Package", "LOA-Connection.json")
        };
        return configs.FirstOrDefault(File.Exists);
    }

    private static void CopyExternalInputs(string install, string caller, string runtime)
    {
        string? selected = SelectConnection(install, caller);
        if (selected != null) File.Copy(selected, Path.Combine(runtime, "LOA-Connection.json"));
        string? engagement = new[] { Path.Combine(install, "LOA-Engagement.json"), Path.Combine(caller, "LOA-Engagement.json") }.FirstOrDefault(File.Exists);
        if (engagement != null) File.Copy(engagement, Path.Combine(runtime, "LOA-Engagement.json"));
    }

    private static void CopyPricingInput(string install, string runtime)
    {
        string prices = Path.Combine(install, "data", "M365SkuPricing.csv");
        if (File.Exists(prices)) File.Copy(prices, Path.Combine(runtime, "data", "M365SkuPricing.csv"), overwrite: true);
    }

    private static int CheckPrerequisites(string pwsh, string caller)
    {
        var start = new ProcessStartInfo(pwsh) { UseShellExecute = false, WorkingDirectory = caller };
        start.ArgumentList.Add("-NoLogo");
        start.ArgumentList.Add("-NoProfile");
        start.ArgumentList.Add("-NonInteractive");
        start.ArgumentList.Add("-Command");
        start.ArgumentList.Add("$ErrorActionPreference='Stop'; Write-Host ('PowerShell: ' + $PSVersionTable.PSVersion); " +
            "$required=@('Microsoft.Graph.Authentication','Microsoft.Graph.Users','Microsoft.Graph.Reports','Microsoft.Graph.Identity.DirectoryManagement','ImportExcel'); " +
            "$missing=@($required | Where-Object { -not (Get-Module -ListAvailable -Name $_) }); " +
            "if ($missing.Count) { Write-Host ('Missing required modules: ' + ($missing -join ', ')); " +
            "Write-Host 'Run these commands in PowerShell 7 to install them for your Windows user:'; " +
            "foreach ($module in $missing) { Write-Host ('    Install-Module ' + $module + ' -Scope CurrentUser') }; " +
            "Write-Host 'Then rerun the same launcher path with --check.'; exit 1 }; " +
            "Write-Host 'Required modules: OK'; if (-not (Get-Module -ListAvailable ExchangeOnlineManagement)) { " +
            "Write-Warning 'ExchangeOnlineManagement is missing; Exchange/compliance collection will be unavailable.'; " +
            "Write-Host 'To enable Exchange/compliance collection, run this command in PowerShell 7:'; " +
            "Write-Host '    Install-Module ExchangeOnlineManagement -RequiredVersion 3.7.2 -Scope CurrentUser'; " +
            "Write-Host 'Then rerun the same launcher path with --check.' }; " +
            "Write-Host 'No tenant connection was made.'; exit 0");
        using Process check = Process.Start(start) ?? throw new IOException("Cannot check PowerShell prerequisites.");
        check.WaitForExit();
        return check.ExitCode;
    }

    private static void DeleteRuntime(string runtime, string parent)
    {
        string root = Path.GetFullPath(runtime);
        string expectedParent = Path.GetFullPath(parent).TrimEnd(Path.DirectorySeparatorChar);
        if (!string.Equals(Path.GetDirectoryName(root), expectedParent, StringComparison.OrdinalIgnoreCase) ||
            !Path.GetFileName(root).StartsWith("run-", StringComparison.Ordinal))
            throw new IOException("Refusing cleanup outside the runtime directory.");
        for (int attempt = 0; attempt < 4; attempt++)
        {
            try { DeleteWithoutFollowingLinks(root); return; }
            catch (IOException) when (attempt < 3) { Thread.Sleep(250); }
        }
    }

    private static void DeleteWithoutFollowingLinks(string path)
    {
        if (!Directory.Exists(path) && !File.Exists(path)) return;
        FileAttributes attrs = File.GetAttributes(path);
        bool directory = attrs.HasFlag(FileAttributes.Directory);
        if (directory && !attrs.HasFlag(FileAttributes.ReparsePoint))
            foreach (string child in Directory.EnumerateFileSystemEntries(path)) DeleteWithoutFollowingLinks(child);
        if (directory) Directory.Delete(path, recursive: false);
        else File.Delete(path);
    }
}
