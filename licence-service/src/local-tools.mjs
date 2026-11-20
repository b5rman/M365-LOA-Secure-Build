import {rejectLinks} from './licence-files.mjs';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {mkdirSync,writeFileSync,rmSync} from 'node:fs';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
export const root=fileURLToPath(new URL('../',import.meta.url));
// Wrangler also reports SQLite constraint rejections as JSON with exit code 1.
export function isD1ConstraintRejection(output) {
  try {
    const message=JSON.parse(output).error?.text;
    return typeof message==='string' && /\bSQLITE_CONSTRAINT(?:_[A-Z]+)?\b/.test(message);
  } catch {return false;}
}
export function wrangler(args,input){const r=spawnSync(process.execPath,[join(root,'node_modules/wrangler/bin/wrangler.js'),...args],{cwd:root,input,encoding:'utf8',timeout:120000,windowsHide:true,env:{...process.env,WRANGLER_SEND_METRICS:'false'}});if(r.error)throw r.error;if(r.status!==0){
  const error=Error((r.stderr||r.stdout||'Wrangler command failed').slice(0,4000));
  error.confirmedRejection=args[0]==='d1' && [r.stdout,r.stderr].some(isD1ConstraintRejection);
  throw error;
}return r.stdout;}
export function privateDir(folder=join(root,'private')){
  rejectLinks(folder);
  mkdirSync(folder,{recursive:true});
  rejectLinks(folder);
  if(process.platform==='win32'){const r=spawnSync('pwsh',['-NoProfile','-NonInteractive','-Command',"$ErrorActionPreference='Stop'; $p=$env:LOA_PRIVATE_DIRECTORY; $sid=[System.Security.Principal.WindowsIdentity]::GetCurrent().User; $a=[System.Security.AccessControl.DirectorySecurity]::new(); $a.SetAccessRuleProtection($true,$false); $a.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow')); [System.IO.FileSystemAclExtensions]::SetAccessControl([System.IO.DirectoryInfo]::new($p),$a)"],{encoding:'utf8',windowsHide:true,env:{...process.env,LOA_PRIVATE_DIRECTORY:folder}});if(r.status!==0)throw Error('Could not protect private licence directory: '+(r.error?.message||r.stderr));}return folder;}
export function query(sql,local=false){const output=wrangler(['d1','execute','loa-licences',local?'--local':'--remote','--command',sql,'--json']);const result=JSON.parse(output);if(!Array.isArray(result)||result.length===0)throw Error('D1 did not confirm query success');if(result.some(x=>x.success===false)){const error=Error('D1 rejected the query');error.confirmedRejection=true;throw error;}if(result.some(x=>x.success!==true||!Array.isArray(x.results)))throw Error('Unexpected D1 result');return result;}
