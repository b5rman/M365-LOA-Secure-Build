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
