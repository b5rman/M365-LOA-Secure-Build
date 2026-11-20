import {resolve} from 'node:path';
import {test} from 'node:test';import assert from 'node:assert/strict';
import {chooseLicence} from '../src/company-selection.mjs';
const id='12345678-1234-4123-8123-123456789abc';
const row={id,label:'Easi',status:'active',expires_at:null};
test('repeat company packages reuse existing key',()=>assert.equal(chooseLicence('easi',[row],null,null).id,id));
test('new company can receive new key',()=>assert.equal(chooseLicence('Other',[row],null,null),null));
test('ambiguous and wrong-company keys require correction',()=>{assert.throws(()=>chooseLicence('Easi',[row,{...row,id:crypto.randomUUID()}],null,null),/multiple/i);assert.throws(()=>chooseLicence('Other',[row],id,null),/company/i);});
test('revoked expired and expiry overrides are blocked',()=>{assert.throws(()=>chooseLicence('Easi',[{...row,status:'revoked'}],null,null),/active/i);assert.throws(()=>chooseLicence('Easi',[{...row,expires_at:1}],null,null),/expired/i);assert.throws(()=>chooseLicence('Easi',[row],null,'2099-01-01T00:00:00Z'),/expiry/i);});

import {parsePackageOptions, inspectionArgs} from '../src/company-selection.mjs';
test('company options forward the explicit trusted release root and ZIP',()=>{
  const options=parsePackageOptions(['--company','Fixture','--release-root','C:/fixture releases','--release-zip','C:/fixture releases/published/run/base.zip']);
  assert.deepEqual(inspectionArgs(options),['inspect','--release-root',resolve('C:/fixture releases'),'--release-zip',resolve('C:/fixture releases/published/run/base.zip')]);
  assert.deepEqual(inspectionArgs(parsePackageOptions(['--company','Fixture'])),['inspect']);
  assert.throws(()=>parsePackageOptions(['--release-root','one','--release-root','two']));
  assert.throws(()=>parsePackageOptions(['--release-root']));
});

test('relative package paths are resolved against the caller directory before Python changes cwd',()=>{
 const args=inspectionArgs(parsePackageOptions(['--company','Fixture','--release-root','custom releases','--release-zip','custom releases/published/run/base.zip']));
 assert.deepEqual(args,['inspect','--release-root',resolve('custom releases'),'--release-zip',resolve('custom releases/published/run/base.zip')]);
});

import {createHash} from 'node:crypto';
import {mkdtempSync,mkdirSync,readdirSync,readFileSync,rmSync,symlinkSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {packageCompany} from '../package-company.mjs';
import {discardUnpublishedPackage,removePackageVerification} from '../src/licence-files.mjs';

test('failed native check discards only the failed delivery and preserves the reused key', t=>{
  const root=mkdtempSync(join(tmpdir(),'loa-package-'));
  t.after(()=>rmSync(root,{recursive:true,force:true}));
  const key='loa_'+'b'.repeat(64);
  writeFileSync(join(root,id+'.key'),key);
  const packages=join(root,'company-packages');
  mkdirSync(join(packages,'previous'),{recursive:true});
  writeFileSync(join(packages,'previous','delivery.zip'),'previous');
  const issued={...row,key_hash:createHash('sha256').update(key).digest('hex')};
  const calls=[];
  const database=sql=>{calls.push(sql);return [{results:[issued]}]};
  function archive(args){
    if(args[0]==='prepare'){
      assert.throws(()=>packageCompany(['--company','Easi'],{
        database:()=>assert.fail('overlapping package read licences'),getPrivateDir:()=>root,archive:()=>({})
      }),/package is in progress/);
    }
    if(args[0]==='inspect') return {sourceZip:'fixture.zip',sourceZipSha256:'hash'};
    const {output}=JSON.parse(readFileSync(args[2]));
    writeFileSync(join(output,'package.pending.zip'),key);
    mkdirSync(join(output,'verification'));
    writeFileSync(join(output,'verification','LOA-Licence.key'),key);
    return {sourceZipSha256:'hash',verificationExe:'fixture'};
  }
  assert.throws(()=>packageCompany(['--company','Easi','--licence-id',id],{
    database,getPrivateDir:()=>root,archive,nativeCheck:()=>({status:1,stderr:'test failure'})
  }),/rejected/);
  assert.deepEqual(readdirSync(packages),['previous']);
  assert.equal(readFileSync(join(packages,'previous','delivery.zip'),'utf8'),'previous');
  assert.equal(readFileSync(join(root,id+'.key'),'utf8'),key);
  assert.equal(calls.length,1);
});

test('package cleanup rejects outside and linked directories',t=>{
  const base=mkdtempSync(join(tmpdir(),'loa-boundary-'));
  t.after(()=>rmSync(base,{recursive:true,force:true}));
  const root=join(base,'packages'), other=join(base,'outside'), folder=join(root,'fixture');
  mkdirSync(folder,{recursive:true}); mkdirSync(other);
  writeFileSync(join(other,'LOA-Licence.key'),'preserve');
  symlinkSync(other,join(folder,'verification'),'junction');
  symlinkSync(other,join(root,'alias'),'junction');
  assert.throws(()=>removePackageVerification(folder,root),/linked/);
  assert.throws(()=>discardUnpublishedPackage(other,root),/Invalid/);
  assert.throws(()=>discardUnpublishedPackage(join(root,'alias'),root),/linked/);
  assert.equal(readFileSync(join(other,'LOA-Licence.key'),'utf8'),'preserve');
});

test('successful publication cleanup keeps the delivery and receipt',t=>{
  const root=mkdtempSync(join(tmpdir(),'loa-published-'));
  t.after(()=>rmSync(root,{recursive:true,force:true}));
  const folder=join(root,'delivery'),verification=join(folder,'verification');
  mkdirSync(verification,{recursive:true});
  for(const name of ['M365-LOA.exe','LOA-Licence.key']) writeFileSync(join(verification,name),'fixture');
  for(const name of ['delivery.zip','RECEIPT.json']) writeFileSync(join(folder,name),'keep');
  removePackageVerification(folder,root);
  removePackageVerification(folder,root);
  assert.deepEqual(readdirSync(folder).sort(),['RECEIPT.json','delivery.zip']);
});
