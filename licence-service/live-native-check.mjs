import {readFileSync,writeFileSync,copyFileSync,mkdirSync,rmSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {spawnSync} from 'node:child_process';
import {root,query,privateDir} from './src/local-tools.mjs';
import {newLicence,issueSql,statusSql} from './src/admin-core.mjs';
const original=resolve(process.argv[2]||'');
if(!original.toLowerCase().endsWith('.exe'))throw Error('Provide the built production EXE path');
const l=newLicence('AUTOMATED NATIVE VERIFICATION — revoke after test');
const folder=join(privateDir(),'native-verification-'+l.id);mkdirSync(folder);
const exe=join(folder,'M365-LOA.exe'),keyFile=join(folder,'LOA-Licence.key');copyFileSync(original,exe);writeFileSync(keyFile,l.key+'\n',{flag:'wx',mode:0o600});
const evidence={startedAt:new Date().toISOString(),exe:original,licenceId:l.id,checks:[]};
function check(expected){const r=spawnSync(exe,['--licence-check'],{encoding:'utf8',windowsHide:true,timeout:30000});if(r.error)throw r.error;if(expected==='active'?(r.status!==0||!r.stdout.includes('Licence valid.')):(r.status===0||!r.stderr.includes('Licence '+expected+'.')))throw Error('Native check failed for '+expected+': '+r.stderr);evidence.checks.push(expected);console.log('Native EXE verified: '+expected);}
let attempted=false;
try{attempted=true;query(issueSql(l));check('active');query(statusSql(l.id,'revoked'));check('revoked');query(statusSql(l.id,'active'));check('active');query(`UPDATE licences SET expires_at=1 WHERE id='${l.id}';`);check('expired');evidence.passed=true;}
finally{try{if(attempted){query(statusSql(l.id,'revoked'));evidence.finalStatus='revoked';}}finally{rmSync(keyFile,{force:true});mkdirSync(join(root,'docs/verification'),{recursive:true});writeFileSync(join(root,'docs/verification/native-live-verification.json'),JSON.stringify(evidence,null,2));}}
