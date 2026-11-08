from pathlib import Path
import subprocess,json,secrets,tempfile,shutil,sys
root=Path(sys.argv[1]).resolve() if len(sys.argv)==2 else Path(__file__).resolve().parent
exe=root/'release-publish/M365-LOA.exe'
if (exe.parent/'LOA-Licence.key').exists():raise RuntimeError('A private key must never enter release-publish')
checks=[]
for args in [['--licence-check'],['-ReportPeriod','D7'],['--audit-log-probe']]:
    result=subprocess.run([str(exe),*args],capture_output=True,text=True,encoding='utf-8',timeout=30)
    if result.returncode==0 or 'LOA-Licence.key is required' not in result.stderr:raise RuntimeError('Production executable did not enforce the licence gate: '+repr(args))
    checks.append({'args':args,'exit_code':result.returncode,'blocked_without_key':True})
with tempfile.TemporaryDirectory(prefix='licence-verification-',dir=root) as folder:
    staged=Path(folder);shutil.copyfile(exe,staged/exe.name)
    (staged/'LOA-Licence.key').write_text('loa_'+secrets.token_hex(32),encoding='utf-8')
    result=subprocess.run([str(staged/exe.name),'--licence-check'],capture_output=True,text=True,encoding='utf-8',timeout=30)
    if result.returncode==0 or 'Licence key not recognised.' not in result.stderr:
        raise RuntimeError('Production EXE could not authenticate the live licence-service decision: '+result.stderr.strip())
    checks.append({'args':['--licence-check'],'authenticated_live_unknown_key':True,'exit_code':result.returncode})
(root/'licence-gate-verification.json').write_text(json.dumps(checks,indent=2),encoding='utf-8')
print('Production audits reject missing keys; native EXE authenticated the live service and rejected an unknown key.')
