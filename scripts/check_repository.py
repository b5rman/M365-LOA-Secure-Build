"""Review the staged source tree before a commit or push. Never prints secret values."""
from pathlib import Path,PurePosixPath
import argparse,json,re,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
PATTERNS={
 'LOA licence key':rb'loa_[a-fA-F0-9]{64}',
 'private PEM key':rb'-----BEGIN (?:[A-Z0-9 ]* )?PRIVATE KEY-----',
 'GitHub token':rb'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})',
 'private JWK scalar':rb'"d"\s*:\s*"[A-Za-z0-9_-]{30,}"',
 'stored credential assignment':rb'(?i)(?:oauth_token|refresh_token|api_token|client_secret|pfx_password)\s*[=:]\s*["\x27][A-Za-z0-9_./+=-]{20,}["\x27]',
 'private-key XML':rb'<(?:RSAKeyValue|ECKeyValue)>',
}
BLOCKED_PARTS={'private','releases','runtime-source','memory-source','node_modules','test-deps','.wrangler','nuget-packages','nuget-http','dotnet-home','bin','obj','backups','output','deliverables'}
BLOCKED_NAMES={'client-config.json','wrangler.jsonc','LOA-Connection.json','LOA-Engagement.json','BuildInfo.cs','payload.bin','vectors.json','LicenceClient.test.cs','RECEIPT.json'}
def findings(name,data):
 p=PurePosixPath(name);out=[]
 if set(p.parts)&BLOCKED_PARTS or p.name in BLOCKED_NAMES or p.suffix.lower() in {'.key','.pfx','.p12','.pem','.exe','.dll','.zip','.sqlite','.db'}:out.append('private/generated path')
 if b'\0' in data:out.append('binary content')
 if len(data)>2*1024*1024:out.append('oversized source')
 out.extend(label for label,pattern in PATTERNS.items() if re.search(pattern,data))
 return out

def git(*args):return subprocess.check_output(['git','-C',str(ROOT),*args])
def check():
 allowed=set(json.loads(git('show',':repository-files.json').decode('utf-8')))
 entries=git('ls-files','--stage','-z').split(b'\0');errors=[];count=0
 for entry in filter(None,entries):
  info,path=entry.split(b'\t',1);mode,oid,stage=info.split();name=path.decode('utf-8');count+=1
  if name not in allowed:errors.append((name,'not in reviewed source manifest'))
  if mode not in (b'100644',b'100755') or stage!=b'0':errors.append((name,'non-regular or conflicted index entry'));continue
  data=git('show',':'+name)
  errors.extend((name,reason) for reason in findings(name,data))
 if not count:errors.append(('<index>','no files staged/tracked'))
 if errors:
  for name,reason in errors:print(name+': '+reason,file=sys.stderr)
  raise SystemExit(1)
 print(f'Publication guard passed: {count} tracked source files; no blocked paths or detected key/credential material.')

def self_test():
 assert findings('safe.py',('loa_'+'a'*64).encode())
 assert findings('licence-service/private/example.txt',b'anything')
 assert findings('licence-service/client-config.json',b'{}')
 assert findings('safe.py',b'-----BEGIN '+b'PRIVATE KEY-----')
 assert findings('safe.py',('ghp_'+'X'*36).encode())
 assert findings('safe.py',b'{"d":"'+b'x'*43+b'"}')
 assert findings('safe.py',b'oauth_token = "'+b'x'*40+b'"')
 assert not findings('licence-service/client-config.example.json',b'{"publicKeySpki":"RESTORE_FROM_BACKUP"}')
 assert not findings('test.py',b"key='loa_'+'a'*64")
 print('Publication guard self-tests passed: 9 cases.')

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--self-test',action='store_true');args=parser.parse_args()
 self_test() if args.self_test else check()
