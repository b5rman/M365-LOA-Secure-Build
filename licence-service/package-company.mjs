import {spawnSync} from 'node:child_process';
import {readFileSync,writeFileSync,statSync,mkdirSync,renameSync,rmSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {randomUUID,createHash} from 'node:crypto';
import {root,privateDir,query} from './src/local-tools.mjs';
import {newLicence,issueSql,statusSql} from './src/admin-core.mjs';
import {chooseLicence,parsePackageOptions,inspectionArgs} from './src/company-selection.mjs';
import {fileURLToPath} from 'node:url';
import {discardUnpublishedPackage,removePackageVerification} from './src/licence-files.mjs';

function python(args){const r=spawnSync('python',[join(root,'company_package.py'),...args],{cwd:root,encoding:'utf8',timeout:120000,windowsHide:true});if(r.error)throw r.error;if(r.status!==0)throw Error(r.stderr.trim()||'Archive preparation failed');return JSON.parse(r.stdout);}
export function packageCompany(args, {database=query, getPrivateDir=privateDir, archive=python, nativeCheck=spawnSync}={}) {
let fresh=null,folder=null,packages=null,requestFile=null,published=false;
try{
 const options=parsePackageOptions(args);
 const company=options['--company']?.trim();
 if(!company||company.length>200||/[\x00-\x1f\x7f]/.test(company))throw Error('Provide a company name of 1–200 characters without control characters.');
 const base=archive(inspectionArgs(options));
 const rows=database('SELECT id,label,status,key_hash,expires_at FROM licences;').flatMap(x=>x.results||[]);
 let selected=chooseLicence(company,rows,options['--licence-id'],options['--expires-at']);
 const privateRoot=getPrivateDir();
 if(!selected){
   const l=newLicence(company,options['--expires-at']);
   const keyFile=join(privateRoot,l.id+'.key');
   writeFileSync(keyFile,l.key+'\n',{flag:'wx',mode:0o600});
   writeFileSync(join(privateRoot,l.id+'.json'),JSON.stringify({id:l.id,label:l.label,expiresAt:l.expiresAt,keyFile,environment:'remote'},null,2),{flag:'wx',mode:0o600});
   fresh=l;database(issueSql(l));selected={id:l.id,label:l.label,key_hash:l.keyHash,status:'active',expires_at:l.expiresAt};
 }
 const keyFile=join(privateRoot,selected.id+'.key');
 if(statSync(keyFile).size>128)throw Error('Local key file is too large.');
 const key=readFileSync(keyFile,'utf8').trim();
 if(!/^loa_[a-f0-9]{64}$/.test(key)||createHash('sha256').update(key).digest('hex')!==selected.key_hash)throw Error('Local key file does not match the selected company licence.');
 packages=join(privateRoot,'company-packages');mkdirSync(packages,{recursive:true});
 const candidate=join(packages,new Date().toISOString().replace(/[:.]/g,'-')+'-'+randomUUID().slice(0,8));
 mkdirSync(candidate); // Exclusive creation establishes ownership before cleanup.
 folder=candidate;
 requestFile=join(privateRoot,randomUUID()+'.package-request.json');
 writeFileSync(requestFile,JSON.stringify({sourceZip:base.sourceZip,output:folder,reserved:true,company,licenceId:selected.id,keyFile,expiresAt:selected.expires_at}),{flag:'wx',mode:0o600});
 const prepared=archive(['prepare','--request-file',requestFile]);
 if(prepared.sourceZipSha256!==base.sourceZipSha256)throw Error('Source release changed during packaging.');
 const check=nativeCheck(prepared.verificationExe,['--licence-check'],{cwd:folder,encoding:'utf8',timeout:30000,windowsHide:true});
 if(check.error)throw check.error;
 if(check.status!==0||!check.stdout.includes('Licence valid. No audit was started.'))throw Error('Packaged EXE rejected the company key: '+check.stderr.trim());
 // Refresh status immediately before publication so a concurrently revoked key is not knowingly delivered.
 const latest=database(`SELECT id,label,status,key_hash,expires_at FROM licences WHERE id='${selected.id}';`).flatMap(x=>x.results||[]);
 chooseLicence(company,latest,selected.id,null);
 if(createHash('sha256').update(readFileSync(prepared.pendingZip)).digest('hex')!==prepared.zipSha256)throw Error('Staged ZIP changed during verification.');
 const receipt={...prepared,createdUtc:new Date().toISOString(),keyIncluded:true,keyReused:!fresh,nativeLicenceCheck:'passed',tenantAuditRun:false};
 delete receipt.pendingZip;delete receipt.verificationExe;delete receipt.verificationKey;
 writeFileSync(join(folder,'RECEIPT.json'),JSON.stringify(receipt,null,2),{flag:'wx'});
 renameSync(prepared.pendingZip,prepared.zip);published=true;
 return receipt;
}catch(error){
 if(fresh&&!published){try{database(statusSql(fresh.id,'revoked'));console.error('Newly issued key revoked after packaging failure: '+fresh.id);}catch{console.error('Could not confirm automatic revocation. Check licence ID '+fresh.id+' before retrying.');}}
 throw error;
}finally{
 if(requestFile)rmSync(requestFile,{force:true});
 if(folder){
   if(published) removePackageVerification(folder,packages);
   else discardUnpublishedPackage(folder,packages);
 }
}
}
if(process.argv[1] && resolve(process.argv[1])===fileURLToPath(import.meta.url)){
  try {console.log(JSON.stringify(packageCompany(process.argv.slice(2)),null,2));}
  catch(error){console.error(error.message);process.exitCode=1;}
}
