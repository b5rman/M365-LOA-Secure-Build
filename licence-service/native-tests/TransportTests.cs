using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
internal sealed class TestTransport(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
{
    internal static HttpMessageHandler? Current;
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request,CancellationToken cancellationToken)=>Task.FromResult(respond(request));
}
internal static class TransportTests
{
    internal static int Run()
    {
        using var signer=ECDsa.Create(ECCurve.NamedCurves.nistP256);
        string pub=Convert.ToBase64String(signer.ExportSubjectPublicKeyInfo());
        string dir=Path.Combine(Path.GetTempPath(),"loa-transport-tests-"+Guid.NewGuid()); Directory.CreateDirectory(dir);
        File.WriteAllText(Path.Combine(dir,"LOA-Licence.key"),"loa_"+new string('a',64));
        string B64(byte[] bytes)=>Convert.ToBase64String(bytes).TrimEnd('=').Replace('+','-').Replace('/','_');
        HttpResponseMessage Valid(HttpRequestMessage request)
        {
            using var body=JsonDocument.Parse(request.Content!.ReadAsStringAsync().Result);
            string key=body.RootElement.GetProperty("key").GetString()!;
            long now=DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            byte[] payload=Encoding.UTF8.GetBytes(JsonSerializer.Serialize(new {version=1,nonce=body.RootElement.GetProperty("nonce").GetString(),keyHash=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(key))).ToLowerInvariant(),status="active",issuedAt=now,expiresAt=now+60}));
            return new(HttpStatusCode.OK){Content=new StringContent(JsonSerializer.Serialize(new {payload=B64(payload),signature=B64(signer.SignData(payload,HashAlgorithmName.SHA256,DSASignatureFormat.IeeeP1363FixedFieldConcatenation))}))};
        }
        var cases=new (string name,Func<HttpRequestMessage,HttpResponseMessage> handler,bool allowed)[]{
            ("HTTP signed active",Valid,true),
            ("HTTP rate limited",_=>new(HttpStatusCode.TooManyRequests){Headers={RetryAfter=new System.Net.Http.Headers.RetryConditionHeaderValue(TimeSpan.FromSeconds(60))}},false),
            ("HTTP failure",_=>new(HttpStatusCode.ServiceUnavailable),false),
            ("HTTP redirect",_=>new(HttpStatusCode.Found){Headers={Location=new Uri("https://example.invalid/other")}},false),
            ("connection failure",_=>throw new HttpRequestException("fixture"),false),
            ("request timeout",_=>throw new TaskCanceledException("fixture"),false),
            ("oversized advertised body",_=>new(HttpStatusCode.OK){Content=new StringContent(new string('x',9000))},false),
            ("oversized streamed body",_=>new(HttpStatusCode.OK){Content=new StreamContent(new NonSeekable(new byte[9000]))},false),
            ("malformed HTTP response",_=>new(HttpStatusCode.OK){Content=new StringContent("{")},false)
        };
        try{foreach(var c in cases){TestTransport.Current=new TestTransport(c.handler);bool allowed=false;try{LicenceClient.Require(dir,"https://example.invalid/v1/validate",pub);allowed=true;}catch(IOException){}finally{TestTransport.Current=null;}if(allowed!=c.allowed)throw new Exception("Transport check failed: "+c.name);Console.WriteLine("PASS "+c.name);}return cases.Length;}
        finally{File.Delete(Path.Combine(dir,"LOA-Licence.key"));Directory.Delete(dir);}
    }
    private sealed class NonSeekable(byte[] data) : MemoryStream(data)
    {
        public override bool CanSeek=>false;
    }
}
