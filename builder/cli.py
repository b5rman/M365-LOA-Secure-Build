"""One operation per invocation; newline-delimited JSON for the Windows UI."""
from pathlib import Path
import datetime, json, os, subprocess, sys, uuid
from core import ROOT, execute, failure_result, no_links, operation_lock, run_text, redact, status, run_console_command

def console_login(action,workspace):
    workspace=no_links(workspace)
    commands={'github-login':['gh','auth','login','--hostname','github.com','--git-protocol','https','--web'],
              'cloudflare-login':['node',str(workspace/'licence-service/node_modules/wrangler/bin/wrangler.js'),'login']}
    if action not in commands:raise ValueError('Unknown sign-in provider.')
    return run_console_command(commands[action],workspace/'licence-service').returncode

def main():
    sys.stdout.reconfigure(encoding='utf-8')
    request={};log=None;logpath=None
    def emit(row):
        # Defense in depth: redact before both display and persistence.
        safe=json.loads(redact_json(row))
        encoded=json.dumps(safe,ensure_ascii=True)
        print(encoded,flush=True)
        if log:log.write(encoded+'\n');log.flush()
    try:
        if sys.version_info<(3,12):raise RuntimeError('Python 3.12 or newer is required.')
        raw=sys.stdin.buffer.readline(65537)
        if len(raw)>65536:raise ValueError('Request too large.')
        request=json.loads(raw.decode('utf-8-sig'))
        workspace=no_links(request.get('workspace') or ROOT)
        source=no_links(request.get('source') or 'D:/M365-LOA-v2')
        folder=no_links(workspace/'licence-service/private/build-manager')
        run_text(['pwsh','-NoProfile','-NonInteractive','-File',str(ROOT/'builder/Protect-State.ps1'),'-Path',str(folder)],ROOT)
        with operation_lock(folder):
            logpath=no_links(folder/(datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]+'.jsonl'))
            with logpath.open('x',encoding='utf-8') as stream:
                log=stream
                emit({'type':'progress','message':'Operation started.','log':str(logpath)})
                action=request.get('action')
                if action in ('github-login','cloudflare-login'):
                    command=[sys.executable,str(Path(__file__).resolve()),'--console-login',action,str(workspace)]
                    emit({'type':'progress','message':'Complete sign-in in the opened console/browser. The app will wait for it to finish.'})
                    result=subprocess.run(command,cwd=workspace/'licence-service',creationflags=subprocess.CREATE_NEW_CONSOLE)
                    if result.returncode:raise RuntimeError('Sign-in did not complete. Refresh Status before retrying.')
                    data=status(workspace,source)
                else:data=execute(workspace,source,request,emit)
                emit({'type':'result','ok':True,**data,'log':str(logpath)})
                log=None
        return 0
    except Exception as error:
        log=None
        failure=failure_result(request.get('action'),error)
        if logpath:
            failure['log']=str(logpath)
            with no_links(logpath).open('a',encoding='utf-8') as stream:
                log=stream;emit(failure);log=None
        else:emit(failure)
        return 1

def redact_json(value):
    def safe(v):
        if isinstance(v,str):return redact(v)
        if isinstance(v,list):return [safe(x) for x in v]
        if isinstance(v,dict):return {k:safe(x) for k,x in v.items()}
        return v
    return json.dumps(safe(value))

if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--console-login':raise SystemExit(console_login(sys.argv[2],sys.argv[3]))
    raise SystemExit(main())
