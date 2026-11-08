import {spawnSync} from 'node:child_process';
import {readFileSync,writeFileSync,statSync,mkdirSync,renameSync,rmSync,rmdirSync,existsSync} from 'node:fs';
import {join,resolve,relative,isAbsolute} from 'node:path';
import {randomUUID,createHash} from 'node:crypto';
import {root,privateDir,query} from './src/local-tools.mjs';
import {newLicence,issueSql,statusSql} from './src/admin-core.mjs';
import {chooseLicence} from './src/company-selection.mjs';
function python(args){const r=spawnSync('python',[join(root,'company_package.py'),...args],{cwd:root,encoding:'utf8',timeout:120000,windowsHide:true});if(r.error)throw r.error;if(r.status!==0)throw Error(r.stderr.trim()||'Archive preparation failed');return JSON.parse(r.stdout);}
const args=process.argv.slice(2), options={};let fresh=null,folder=null,requestFile=null,published=false;
try{
 for(let i=0;i<args.length;i+=2){const name=args[i],value=args[i+1];if(!['--company','--licence-id','--release-zip','--expires-at'].includes(name)||value===undefined||Object.hasOwn(options,name))throw Error('Invalid company packaging arguments');options[name]=value;}
 const company=options['--company']?.trim();
 if(!company||company.length>200||/[\x00-\x1f\x7f]/.test(company))throw Error('Provide a company name of 1–200 characters without control characters.');
 const base=python(['inspect',...(options['--release-zip']?['--release-zip',options['--release-zip']]:[])]);
 const rows=query('SELECT id,label,status,key_hash,expires_at FROM licences;').flatMap(x=>x.results||[]);
 let selected=chooseLicence(company,rows,options['--licence-id'],options['--expires-at']);
 const privateRoot=privateDir();
 if(!selected){
   const l=newLicence(company,options['--expires-at']);
   const keyFile=join(privateRoot,l.id+'.key');
   writeFileSync(keyFile,l.key+'\n',{flag:'wx',mode:0o600});
   writeFileSync(join(privateRoot,l.id+'.json'),JSON.stringify({id:l.id,label:l.label,expiresAt:l.expiresAt,keyFile,environment:'remote'},null,2),{flag:'wx',mode:0o600});
   fresh=l;query(issueSql(l));selected={id:l.id,label:l.label,key_hash:l.keyHash,status:'active',expires_at:l.expiresAt};
 }
 const keyFile=join(privateRoot,selected.id+'.key');
 if(statSync(keyFile).size>128)throw Error('Local key file is too large.');
 const key=readFileSync(keyFile,'utf8').trim();
 if(!/^loa_[a-f0-9]{64}$/.test(key)||createHash('sha256').update(key).digest('hex')!==selected.key_hash)throw Error('Local key file does not match the selected company licence.');
 const packages=join(privateRoot,'company-packages');mkdirSync(packages,{recursive:true});
 folder=join(packages,new Date().toISOString().replace(/[:.]/g,'-')+'-'+randomUUID().slice(0,8));
 requestFile=join(privateRoot,randomUUID()+'.package-request.json');
 writeFileSync(requestFile,JSON.stringify({sourceZip:base.sourceZip,output:folder,company,licenceId:selected.id,keyFile,expiresAt:selected.expires_at}),{flag:'wx',mode:0o600});
 const prepared=python(['prepare','--request-file',requestFile]);
 if(prepared.sourceZipSha256!==base.sourceZipSha256)throw Error('Source release changed during packaging.');
 const check=spawnSync(prepared.verificationExe,['--licence-check'],{cwd:folder,encoding:'utf8',timeout:30000,windowsHide:true});
 if(check.error)throw check.error;
 if(check.status!==0||!check.stdout.includes('Licence valid. No audit was started.'))throw Error('Packaged EXE rejected the company key: '+check.stderr.trim());
 // Refresh status immediately before publication so a concurrently revoked key is not knowingly delivered.
 const latest=query(`SELECT id,label,status,key_hash,expires_at FROM licences WHERE id='${selected.id}';`).flatMap(x=>x.results||[]);
 chooseLicence(company,latest,selected.id,null);
 if(createHash('sha256').update(readFileSync(prepared.pendingZip)).digest('hex')!==prepared.zipSha256)throw Error('Staged ZIP changed during verification.');
 const receipt={...prepared,createdUtc:new Date().toISOString(),keyIncluded:true,keyReused:!fresh,nativeLicenceCheck:'passed',tenantAuditRun:false};
 delete receipt.pendingZip;delete receipt.verificationExe;delete receipt.verificationKey;
 writeFileSync(join(folder,'RECEIPT.json'),JSON.stringify(receipt,null,2),{flag:'wx'});
 renameSync(prepared.pendingZip,prepared.zip);published=true;
 console.log(JSON.stringify(receipt,null,2));
}catch(error){
 if(fresh&&!published){try{query(statusSql(fresh.id,'revoked'));console.error('Newly issued key revoked after packaging failure: '+fresh.id);}catch{console.error('Could not confirm automatic revocation. Check licence ID '+fresh.id+' before retrying.');}}
 console.error(error.message);process.exitCode=1;
}finally{
 if(requestFile)rmSync(requestFile,{force:true});
 if(folder){const verification=join(folder,'verification');const boundary=relative(join(root,'private','company-packages'),verification);if(!boundary.startsWith('..')&&!isAbsolute(boundary)&&existsSync(verification)){for(const name of ['M365-LOA.exe','LOA-Licence.key'])rmSync(join(verification,name),{force:true});rmdirSync(verification);}}
}
