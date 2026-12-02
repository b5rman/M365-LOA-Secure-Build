from pathlib import Path
import json,os,subprocess,sys,time
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'test-deps'))
import psutil
baseline='--baseline' in sys.argv
kind='file-based' if baseline else 'secure-native'
command=[os.environ.get('LOA_BUILD_PWSH', 'pwsh'),'-NoProfile','-File',str(ROOT/'verify-reports.ps1')] if baseline else [str(ROOT/'report-fixture-publish/M365-LOA.exe'),'-OutputFolder',str(ROOT/'native-report-evidence')]
log=ROOT/(kind+'-report.log')
started=time.monotonic()
peak_rss=peak_private=0
with log.open('w',encoding='utf-8') as output:
    process=subprocess.Popen(command,cwd=ROOT,stdout=output,stderr=subprocess.STDOUT)
    parent=psutil.Process(process.pid)
    while process.poll() is None:
        try: processes=[parent]+parent.children(recursive=True)
        except psutil.NoSuchProcess: processes=[]
        rss=private=0
        for item in processes:
            try:
                info=item.memory_info()
                rss+=info.rss
                private+=getattr(info,'private',info.vms)
            except (psutil.NoSuchProcess,psutil.AccessDenied): pass
        peak_rss=max(peak_rss,rss)
        peak_private=max(peak_private,private)
        time.sleep(.1)
    code=process.wait()
result={'kind':kind,'exit_code':code,'elapsed_seconds':round(time.monotonic()-started,2),
        'peak_combined_working_set_mib':round(peak_rss/1048576,1),
        'peak_combined_private_mib':round(peak_private/1048576,1),
        'synthetic_users':3,'live_tenant_called':False,'sampling_seconds':.1}
if not baseline and code==0:
    evidence=json.loads((ROOT/'native-report-evidence/result.json').read_text(encoding='utf-8-sig'))
    assert evidence['DefaultDeliverables']==3 and evidence['ProprietaryScriptsExtracted']==0
    result['report_verification']=evidence
(ROOT/(kind+'-memory.json')).write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
if code: print(log.read_text(encoding='utf-8')[-5000:])
raise SystemExit(code)
