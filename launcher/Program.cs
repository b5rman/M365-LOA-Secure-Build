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

    public static int Main(string[] args)
    {
        // Capture ownership before PowerShell joins the console. A shell-launched
        // command already shares its console and must return without prompting.
        bool keepConsoleOpen = args.Length == 0 && OwnsConsole();
        string? runtime = null;
        string? runtimeParent = null;
        int exitCode = 1;
        Console.CancelKeyPress += (_, e) => { cancelled = true; e.Cancel = true; };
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
            if (keepConsoleOpen)
            {
                try
                {
                    Console.WriteLine();
                    Console.WriteLine("Press Enter to close this window.");
                    Console.ReadLine();
                }
                catch (Exception ex) when (ex is IOException or InvalidOperationException or ObjectDisposedException)
                {
                    // The window may already have been closed. Preserve the audit's
                    // exit code; runtime cleanup has completed before this prompt.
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

    private static void CopyExternalInputs(string install, string caller, string runtime)
    {
        string[] configs = {
            Path.Combine(install, "LOA-Connection.json"), Path.Combine(caller, "LOA-Connection.json"),
            Path.Combine(install, "M365-LOA-Audit-Package", "LOA-Connection.json"),
            Path.Combine(caller, "M365-LOA-Audit-Package", "LOA-Connection.json")
        };
        string? selected = configs.FirstOrDefault(File.Exists);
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
