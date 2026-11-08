using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
if(args.Length==3 && args[0]=="--live") {using var cfg=JsonDocument.Parse(File.ReadAllText(args[1])); LicenceClient.Require(Path.GetDirectoryName(Path.GetFullPath(args[2]))!,cfg.RootElement.GetProperty("endpoint").GetString()!,cfg.RootElement.GetProperty("publicKeySpki").GetString()!); Console.WriteLine("LIVE LICENCE ACCEPTED");return;}
using var vectors=JsonDocument.Parse(File.ReadAllText(args[0]));
var root=vectors.RootElement; var pub=root.GetProperty("publicKey").GetString()!;var nonce=root.GetProperty("nonce").GetString()!;var hash=root.GetProperty("keyHash").GetString()!;var now=root.GetProperty("now").GetInt64();int passed=0;
foreach(var c in root.GetProperty("cases").EnumerateArray()) {bool accepted=false;try{LicenceClient.ValidateEnvelope(c.GetProperty("envelope").GetString()!,pub,nonce,hash,now);accepted=true;}catch(IOException){}if(accepted!=c.GetProperty("accepted").GetBoolean())throw new Exception("Wrong outcome: "+c.GetProperty("name").GetString());Console.WriteLine("PASS "+c.GetProperty("name").GetString());passed++;}
var temp=Path.Combine(Path.GetTempPath(),"loa-licence-tests-"+Guid.NewGuid());Directory.CreateDirectory(temp);try{try{LicenceClient.Require(temp,"https://example.invalid/v1/validate",pub);throw new Exception("Missing key allowed");}catch(IOException ex)when(ex.Message.Contains("LOA-Licence.key")){passed++;}File.WriteAllText(Path.Combine(temp,"LOA-Licence.key"),"bad");try{LicenceClient.Require(temp,"https://example.invalid/v1/validate",pub);throw new Exception("Malformed key allowed");}catch(IOException ex)when(ex.Message.Contains("format")){passed++;}}finally{File.Delete(Path.Combine(temp,"LOA-Licence.key"));Directory.Delete(temp);}
passed += TransportTests.Run();
Console.WriteLine($"{passed} native licence checks passed");
