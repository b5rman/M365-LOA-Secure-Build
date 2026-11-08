// Appended to Program.cs by the private release adapter; uses existing/implicit usings.
internal static class LicenceClient
{
    private static bool Hex(string text, int size) => text.Length == size && text.All(c => c is >= '0' and <= '9' or >= 'a' and <= 'f');
    public static void Require(string install, string endpoint, string publicKey)
    {
        string path = Path.Combine(install, "LOA-Licence.key");
        if (!File.Exists(path)) throw new IOException("LOA-Licence.key is required beside the EXE. Obtain a licence key from the maintainer.");
        string key;
        using (var file = File.OpenRead(path))
        {
            if (file.Length > 128) throw new IOException("LOA-Licence.key has an invalid format.");
            using var reader = new StreamReader(file, System.Text.Encoding.UTF8, true);
            key = reader.ReadToEnd().Trim();
        }
        if (!key.StartsWith("loa_", StringComparison.Ordinal) || !Hex(key[4..], 64)) throw new IOException("LOA-Licence.key has an invalid format.");
        try { ValidateOnline(key, endpoint, publicKey).GetAwaiter().GetResult(); }
        catch (IOException) { throw; }
        catch { throw new IOException("Licence validation could not be completed. Check internet access and try again; the audit was not started."); }
    }

    private static async Task ValidateOnline(string key, string endpoint, string publicKey)
    {
        var uri = new Uri(endpoint, UriKind.Absolute);
        if (uri.Scheme != "https" || !string.IsNullOrEmpty(uri.UserInfo)) throw new IOException("The licence service configuration is invalid.");
        string nonce = Convert.ToHexString(System.Security.Cryptography.RandomNumberGenerator.GetBytes(32)).ToLowerInvariant();
        string hash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(key))).ToLowerInvariant();
        using var handler = new System.Net.Http.HttpClientHandler { AllowAutoRedirect = false };
        using var client = new System.Net.Http.HttpClient(handler);
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(15));
        using var request = new System.Net.Http.HttpRequestMessage(System.Net.Http.HttpMethod.Post, uri);
        // Both values are constrained to fixed ASCII alphabets; no reflection-based JSON serialization in NativeAOT.
        request.Content = new System.Net.Http.StringContent("{\"key\":\"" + key + "\",\"nonce\":\"" + nonce + "\"}", System.Text.Encoding.UTF8, "application/json");
        request.Headers.UserAgent.ParseAdd("M365-LOA-Secure/1.0");
        using var response = await client.SendAsync(request, System.Net.Http.HttpCompletionOption.ResponseHeadersRead, timeout.Token);
        if (response.StatusCode != System.Net.HttpStatusCode.OK) throw new IOException("Licence service unavailable. Try again later; the audit was not started.");
        if (response.Content.Headers.ContentLength > 8192) throw new IOException("Invalid licence-service response.");
        using var stream = await response.Content.ReadAsStreamAsync(timeout.Token);
        using var buffer = new MemoryStream();
        var chunk = new byte[1024];
        while (true)
        {
            int count = await stream.ReadAsync(chunk, timeout.Token);
            if (count == 0) break;
            if (buffer.Length + count > 8192) throw new IOException("Invalid licence-service response.");
            buffer.Write(chunk, 0, count);
        }
        ValidateEnvelope(System.Text.Encoding.UTF8.GetString(buffer.ToArray()), publicKey, nonce, hash, DateTimeOffset.UtcNow.ToUnixTimeSeconds());
    }

    public static void ValidateEnvelope(string envelope, string publicKey, string nonce, string keyHash, long now)
    {
        try
        {
            if (envelope.Length > 8192) throw new FormatException();
            using var outer = System.Text.Json.JsonDocument.Parse(envelope);
            byte[] payload = Decode(outer.RootElement.GetProperty("payload").GetString()!);
            byte[] signature = Decode(outer.RootElement.GetProperty("signature").GetString()!);
            using var verifier = System.Security.Cryptography.ECDsa.Create();
            verifier.ImportSubjectPublicKeyInfo(Convert.FromBase64String(publicKey), out int consumed);
            if (consumed != Convert.FromBase64String(publicKey).Length || signature.Length != 64 ||
                !verifier.VerifyData(payload, signature, System.Security.Cryptography.HashAlgorithmName.SHA256, System.Security.Cryptography.DSASignatureFormat.IeeeP1363FixedFieldConcatenation)) throw new FormatException();
            using var doc = System.Text.Json.JsonDocument.Parse(payload);
            var value = doc.RootElement;
            long issued = value.GetProperty("issuedAt").GetInt64(), expires = value.GetProperty("expiresAt").GetInt64();
            if (value.GetProperty("version").GetInt32() != 1 || value.GetProperty("nonce").GetString() != nonce ||
                value.GetProperty("keyHash").GetString() != keyHash || issued > now + 90 || issued < now - 90 ||
                expires <= now || expires <= issued || expires - issued > 120) throw new FormatException();
            switch (value.GetProperty("status").GetString())
            {
                case "active": return;
                case "revoked": throw new IOException("Licence revoked. Contact the maintainer; the audit was not started.");
                case "expired": throw new IOException("Licence expired. Contact the maintainer; the audit was not started.");
                case "invalid": throw new IOException("Licence key not recognised. Contact the maintainer; the audit was not started.");
                default: throw new FormatException();
            }
        }
        catch (IOException) { throw; }
        catch { throw new IOException("Licence response could not be verified. Check the computer clock or contact the maintainer; the audit was not started."); }
    }

    private static byte[] Decode(string value)
    {
        if (value.Length == 0 || value.Any(c => !(char.IsAsciiLetterOrDigit(c) || c is '-' or '_'))) throw new FormatException();
        string padded = value.Replace('-', '+').Replace('_', '/');
        return Convert.FromBase64String(padded.PadRight((padded.Length + 3) / 4 * 4, '='));
    }
}
