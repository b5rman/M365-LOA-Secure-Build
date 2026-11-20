import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {issueSql,statusSql,newLicence,setExpirySql,deleteSql} from '../src/admin-core.mjs';
const schema=readFileSync(new URL('../schema.sql',import.meta.url),'utf8');
test('issue stores hash only and safely quotes hostile label',()=>{const d=new DatabaseSync(':memory:');d.exec(schema);const licence=newLicence("O'Brien'); DROP TABLE licences; --");d.exec(issueSql(licence));const row=d.prepare('SELECT * FROM licences').get();assert.equal(row.label,licence.label);assert.equal(row.key_hash.length,64);assert.ok(!issueSql(licence).includes(licence.key));assert.match(licence.key,/^loa_[a-f0-9]{64}$/);assert.equal(d.prepare('SELECT count(*) n FROM licence_events').get().n,1);d.close();});
test('revoke and reactivate update status and record events',()=>{const d=new DatabaseSync(':memory:');d.exec(schema);const l=newLicence('test');d.exec(issueSql(l));for(const status of ['revoked','revoked','active']){d.exec(statusSql(l.id,status));assert.equal(d.prepare('SELECT status FROM licences').get().status,status);}assert.equal(d.prepare('SELECT count(*) n FROM licence_events').get().n,4);d.close();});
test('identifiers, status, label and expiry validated',()=>{assert.throws(()=>statusSql("';DROP",'active'));assert.throws(()=>statusSql(crypto.randomUUID(),'oops'));for(const label of ['', 'a'.repeat(201),'line\nbreak'])assert.throws(()=>newLicence(label));for(const exp of ['yesterday','2025-01-01','2026-99-99T00:00:00Z'])assert.throws(()=>newLicence('test',exp));assert.equal(newLicence('test','2099-01-01T00:00:00Z').expiresAt,4070908800);});

function dbWithLicence(){const d=new DatabaseSync(':memory:');d.exec('PRAGMA foreign_keys=ON;');d.exec(schema);const l=newLicence('expiry/delete test');d.exec(issueSql(l));return {d,l};}
test('expiry changes keep the same key and revoked state; no-expiry clears date',()=>{const {d,l}=dbWithLicence();d.exec(statusSql(l.id,'revoked'));d.exec(setExpirySql(l.id,'2099-01-01T00:00:00Z'));let r=d.prepare('SELECT * FROM licences').get();assert.equal(r.key_hash,l.keyHash);assert.equal(r.status,'revoked');assert.equal(r.expires_at,4070908800);d.exec(setExpirySql(l.id,null));assert.equal(d.prepare('SELECT expires_at FROM licences').get().expires_at,null);assert.equal(d.prepare("SELECT count(*) n FROM licence_events WHERE action LIKE 'expiry:%'").get().n,2);d.close();});
test('expiry can renew an expired key and invalid dates never generate SQL',()=>{const {d,l}=dbWithLicence();d.exec('UPDATE licences SET expires_at=1');d.exec(setExpirySql(l.id,'2099-01-01T00:00:00Z'));assert.equal(d.prepare('SELECT expires_at FROM licences').get().expires_at,4070908800);for(const v of ['',undefined,'yesterday','2020-01-01T00:00:00Z','2099-02-30T00:00:00Z',"2099-01-01T00:00:00Z';DELETE"]){assert.throws(()=>setExpirySql(l.id,v));}assert.throws(()=>setExpirySql('bad',null));d.close();});
test('unknown expiry/delete targets leave no history or changes',()=>{const {d}=dbWithLicence();const missing=crypto.randomUUID();d.exec(setExpirySql(missing,null));d.exec(deleteSql(missing));assert.equal(d.prepare('SELECT count(*) n FROM licence_events').get().n,1);assert.equal(d.prepare('SELECT count(*) n FROM deleted_licences').get().n,0);d.close();});
test('delete requires revocation and atomically archives metadata/history without keys',()=>{const {d,l}=dbWithLicence();assert.equal(d.prepare(deleteSql(l.id)).all().length,0);assert.throws(()=>d.prepare('DELETE FROM licences WHERE id=?').run(l.id),/Revoke/);d.exec(statusSql(l.id,'revoked'));const deleted=d.prepare(deleteSql(l.id)).all();assert.equal(deleted.length,1);assert.equal(deleted[0].status,'deleted');assert.equal(d.prepare('SELECT count(*) n FROM licences').get().n,0);assert.equal(d.prepare('SELECT count(*) n FROM licence_events').get().n,0);const archived=d.prepare('SELECT * FROM deleted_licences').get();assert.equal(archived.id,l.id);assert.equal(archived.label,l.label);assert.ok(JSON.parse(archived.events_json).some(e=>e.action==='revoked'));assert.ok(!JSON.stringify(archived).includes(l.keyHash));assert.ok(!JSON.stringify(archived).includes(l.key));d.exec(statusSql(l.id,'active'));d.exec(setExpirySql(l.id,null));assert.equal(d.prepare('SELECT count(*) n FROM licences').get().n,0);d.close();});
test('archive failure rolls back deletion and dependent event removal',()=>{const {d,l}=dbWithLicence();d.exec(statusSql(l.id,'revoked'));d.exec("CREATE TRIGGER fail_archive BEFORE INSERT ON deleted_licences BEGIN SELECT RAISE(ABORT,'archive failed'); END;");assert.throws(()=>d.exec(deleteSql(l.id)),/archive failed/);assert.equal(d.prepare('SELECT status FROM licences').get().status,'revoked');assert.equal(d.prepare('SELECT count(*) n FROM licence_events').get().n,2);d.close();});

import {licenceByIdSql,setExpiryUnixSql} from '../src/admin-core.mjs';
test('guarded lookups and expiry probes operate on the selected UUID',()=>{
  const {d,l}=dbWithLicence();
  assert.throws(()=>licenceByIdSql('invalid'));
  for(const value of [-1,1.5,Infinity,2**53]) assert.throws(()=>setExpiryUnixSql(l.id,value));
  d.exec(setExpiryUnixSql(l.id,1));
  assert.equal(d.prepare(licenceByIdSql(l.id)).get().expires_at,1);
  d.close();
});

import {existsSync,mkdtempSync,readdirSync,rmSync,writeFileSync,symlinkSync,unlinkSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {publishIssuedLicence,removeLicenceFiles,deleteLicence,rollbackFreshLicence} from '../src/licence-files.mjs';
function privateFixture(t) {
  const directory=mkdtempSync(join(tmpdir(),'loa-key-'));
  t.after(()=>rmSync(directory,{recursive:true,force:true}));
  const licence=newLicence('fixture');
  return {directory,licence,key:join(directory,licence.id+'.key'),meta:join(directory,licence.id+'.json')};
}

test('lost insert reply reconciles the stored hash and preserves the original key',t=>{
  const {directory,licence,key}=privateFixture(t);
  const d=new DatabaseSync(':memory:'); t.after(()=>d.close()); d.exec(schema);
  const query=sql=>{
    if(sql.startsWith('INSERT')){d.exec(sql);throw Error('lost reply');}
    return [{results:d.prepare(sql).all()}];
  };
  assert.equal(publishIssuedLicence(directory,licence,query),key);
  assert.equal(readFileSync(key,'utf8').trim(),licence.key);
});
test('confirmed rejection cleans files, uncertain issuance preserves them',t=>{
  const {directory,licence,key,meta}=privateFixture(t);
  const query=sql=>{
    if(sql.startsWith('SELECT'))return [{results:[]}];
    throw Object.assign(Error('rejected'),{confirmedRejection:true});
  };
  assert.throws(()=>publishIssuedLicence(directory,licence,query),/rejected/);
  assert.deepEqual(readdirSync(directory),[]);
  assert.throws(()=>publishIssuedLicence(directory,licence,()=>{throw Error('offline')}),/retained/);
  assert.ok(existsSync(key)&&existsSync(meta));
});
test('metadata collision cleans only the newly created file',t=>{
  const {directory,licence,key,meta}=privateFixture(t);
  writeFileSync(meta,'previous');
  assert.throws(()=>publishIssuedLicence(directory,licence,()=>assert.fail()),/EEXIST/);
  assert.equal(existsSync(key),false);
  assert.equal(readFileSync(meta,'utf8'),'previous');
});
test('archived delete retries local cleanup and linked metadata never deletes a key',t=>{
  const {directory,licence,key,meta}=privateFixture(t);
  publishIssuedLicence(directory,licence,()=>[]);
  assert.throws(()=>deleteLicence(directory,licence.id,()=>[{results:[]}],'remote'),/not revoked/);
  assert.throws(()=>rollbackFreshLicence(licence.id,()=>[],directory),/unconfirmed/);
  unlinkSync(meta);symlinkSync(directory,meta,'junction');
  assert.throws(()=>removeLicenceFiles(directory,licence.id,'remote'),/linked/);
  assert.ok(existsSync(key));
  unlinkSync(meta);
  assert.throws(()=>removeLicenceFiles(directory,licence.id,'local'),/ownership/);
  assert.throws(()=>deleteLicence(directory,licence.id,()=>assert.fail('unexpected database delete'),'remote'),/ownership/);
  assert.ok(existsSync(key));
  writeFileSync(meta,JSON.stringify({id:licence.id,environment:'remote'}));
  deleteLicence(directory,licence.id,sql=>[{results:sql.startsWith('SELECT')?[{id:licence.id,status:'deleted'}]:[]}],'remote');
  assert.equal(existsSync(key),false);
});
test('rollback archives the failed issuance and allows packaging the same company again',t=>{
  const {directory,licence}=privateFixture(t);
  const db=new DatabaseSync(':memory:'); t.after(()=>db.close()); db.exec(schema);
  const query=sql=>sql.split(';').filter(statement=>statement.trim()).map(statement=>({
    results:db.prepare(statement).all()
  }));
  publishIssuedLicence(directory,licence,query);
  rollbackFreshLicence(licence.id,query,directory);
  assert.deepEqual(readdirSync(directory),[]);
  assert.equal(db.prepare('SELECT id FROM deleted_licences').get().id,licence.id);
  assert.equal(db.prepare('SELECT count(*) AS n FROM licences').get().n,0);
  const replacement=newLicence(licence.label);
  publishIssuedLicence(directory,replacement,query);
  assert.equal(db.prepare('SELECT id FROM licences WHERE label=?').get(licence.label).id,replacement.id);
});

import {privateDir,isD1ConstraintRejection} from '../src/local-tools.mjs';
test('private directory preparation rejects a junction before creating children or changing permissions',t=>{
  const {directory}=privateFixture(t);
  const alias=join(directory,'alias');
  symlinkSync(directory,alias,'junction');
  assert.throws(()=>privateDir(join(alias,'child')),/linked/);
  assert.equal(existsSync(join(directory,'child')),false);
});
test('Wrangler structured constraint rejection is distinct from unavailable database',()=>{
  assert.equal(isD1ConstraintRejection(JSON.stringify({error:{text:'UNIQUE constraint failed: fixture.n: SQLITE_CONSTRAINT (extended: SQLITE_CONSTRAINT_UNIQUE)'}})),true);
  for(const output of ['', 'connection closed', JSON.stringify({error:{text:'timeout'}})]) assert.equal(isD1ConstraintRejection(output),false);
});
