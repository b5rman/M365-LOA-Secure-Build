import {writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {newLicence,issueSql,statusSql,setExpirySql,deleteSql,assertId} from './src/admin-core.mjs';
import {query,privateDir} from './src/local-tools.mjs';
const args=process.argv.slice(2);const local=args.includes('--local');if(local)args.splice(args.indexOf('--local'),1);
try{
 const [command,value,expiry]=args;
 if(command==='issue' && value && args.length<=3){const l=newLicence(value,expiry);const folder=privateDir();const keyFile=join(folder,l.id+'.key');writeFileSync(keyFile,l.key+'\n',{flag:'wx',mode:0o600});writeFileSync(join(folder,l.id+'.json'),JSON.stringify({id:l.id,label:l.label,expiresAt:l.expiresAt,keyFile,environment:local?'local':'remote'},null,2),{flag:'wx',mode:0o600});query(issueSql(l),local);console.log(JSON.stringify({id:l.id,label:l.label,status:'active',keyFile,expiresAt:l.expiresAt},null,2));}
 else if(['revoke','reactivate'].includes(command)&&args.length===2){assertId(value);const rows=query(statusSql(value,command==='revoke'?'revoked':'active'),local).flatMap(x=>x.results||[]);if(rows.length!==1)throw Error('Licence ID not found; no licence changed.');console.log(JSON.stringify(rows[0],null,2));}
 else if(command==='set-expiry'&&args.length===3){const rows=query(setExpirySql(value,expiry==='--no-expiry'?null:expiry),local).flatMap(x=>x.results||[]);if(rows.length!==1)throw Error('Licence ID not found; no licence changed.');console.log(JSON.stringify(rows[0],null,2));}
 else if(command==='delete'&&args.length===3&&expiry==='--confirm-delete'){const rows=query(deleteSql(value),local).flatMap(x=>x.results||[]);if(rows.length!==1)throw Error('Licence not found or not revoked. Revoke it first; no licence deleted.');console.log(JSON.stringify(rows[0],null,2));}
 else if(command==='list'&&args.length===2&&value==='--include-deleted'){console.log(JSON.stringify(query("SELECT id,label,status,expires_at,created_at,updated_at,NULL AS deleted_at FROM licences UNION ALL SELECT id,label,'deleted' AS status,expires_at,created_at,updated_at,deleted_at FROM deleted_licences ORDER BY created_at DESC;",local).flatMap(x=>x.results||[]),null,2));}
 else if(command==='list'&&args.length===1){console.log(JSON.stringify(query('SELECT id,label,status,expires_at,created_at,updated_at FROM licences ORDER BY created_at DESC;',local).flatMap(x=>x.results||[]),null,2));}
 else throw Error('Usage: node admin.mjs issue "Company label" [YYYY-MM-DDTHH:mm:ssZ] | list | revoke <UUID> | reactivate <UUID> | set-expiry <UUID> <UTC-date-or---no-expiry> | delete <UUID> --confirm-delete | list --include-deleted [--local]');
}catch(error){console.error(error.message);process.exitCode=1;}
