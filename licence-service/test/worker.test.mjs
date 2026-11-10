import { test } from 'node:test';
import assert from 'node:assert/strict';
import worker from '../src/worker.mjs';
const key = 'loa_' + 'a'.repeat(64), nonce = 'b'.repeat(64);
const pair = await crypto.subtle.generateKey({name:'ECDSA',namedCurve:'P-256'},true,['sign','verify']);
const secret = JSON.stringify(await crypto.subtle.exportKey('jwk',pair.privateKey));
function env(row, failure=false) {return {VALIDATION_LIMITER:{async limit(){return {success:true};}},SIGNING_JWK:secret,DB:{prepare(sql){assert.match(sql,/WHERE key_hash = \?/);return {bind(hash){assert.match(hash,/^[a-f0-9]{64}$/);return {async first(){if(failure)throw Error('private DB error');return row;}};}};}}};}
function req(body={key,nonce}) {return new Request('https://licence.example/v1/validate',{method:'POST',headers:{'content-type':'application/json','cf-connecting-ip':'192.0.2.1'},body:JSON.stringify(body)});}
async function decision(row) {const response=await worker.fetch(req(),env(row));assert.equal(response.status,200);assert.equal(response.headers.get('cache-control'),'no-store');const envelope=await response.json();assert.equal(await crypto.subtle.verify({name:'ECDSA',hash:'SHA-256'},pair.publicKey,Buffer.from(envelope.signature,'base64url'),Buffer.from(envelope.payload,'base64url')),true);const payload=JSON.parse(Buffer.from(envelope.payload,'base64url'));assert.equal(payload.nonce,nonce);assert.equal(payload.version,1);assert.equal(payload.expiresAt-payload.issuedAt,60);assert.match(payload.keyHash,/^[a-f0-9]{64}$/);return payload.status;}
test('active key returns signed nonce-bound decision',async()=>assert.equal(await decision({status:'active',expires_at:null}),'active'));
test('revoked key is denied',async()=>assert.equal(await decision({status:'revoked',expires_at:null}),'revoked'));
test('unknown key is denied',async()=>assert.equal(await decision(null),'invalid'));
test('expired key is denied',async()=>assert.equal(await decision({status:'active',expires_at:1}),'expired'));
test('expiry at current second is denied',async()=>assert.equal(await decision({status:'active',expires_at:Math.floor(Date.now()/1000)}),'expired'));
test('unexpected database status fails closed',async()=>assert.equal(await decision({status:'other',expires_at:null}),'invalid'));
test('bad key and nonce never query database',async()=>{for(const body of [{key:'bad',nonce},{key,nonce:'bad'},{key:[key],nonce},{key,nonce:[nonce]},{key,nonce,extra:true},null])assert.equal((await worker.fetch(req(body),{})).status,400);});
test('malformed JSON denied',async()=>assert.equal((await worker.fetch(new Request('https://licence.example/v1/validate',{method:'POST',headers:{'content-type':'application/json'},body:'{' }),{})).status,400));
test('oversized body denied',async()=>assert.equal((await worker.fetch(req({key,nonce,padding:'x'.repeat(5000)}),{})).status,413));
test('database and signing errors fail closed without leaking details',async()=>{for(const e of [env(null,true),{...env({status:'active'}),SIGNING_JWK:'bad'}]){const r=await worker.fetch(req(),e);assert.equal(r.status,503);assert.doesNotMatch(await r.text(),/private DB|JWK|stack/);}});
test('only POST validation and GET health are exposed',async()=>{assert.equal((await worker.fetch(new Request('https://licence.example/v1/validate'),{})).status,405);assert.equal((await worker.fetch(new Request('https://licence.example/admin'),{})).status,404);assert.equal((await worker.fetch(new Request('https://licence.example/health'),{})).status,200);});

test('rate limit stops database and signing work and gives retry guidance',async()=>{
  let calls=0;
  const limited={VALIDATION_LIMITER:{async limit({key:bucket}){calls++;assert.equal(bucket,'validate:192.0.2.1');return {success:false};}}};
  const response=await worker.fetch(req(),limited);
  assert.equal(response.status,429);assert.equal(response.headers.get('retry-after'),'60');
  assert.equal(response.headers.get('cache-control'),'no-store');assert.equal(calls,1);
  assert.deepEqual(await response.json(),{error:'too_many_requests'});
});
test('limiter is independent of licence keys and caller forwarded headers',async()=>{
  const buckets=[];const e=env(null);e.VALIDATION_LIMITER={async limit({key}){buckets.push(key);return {success:true};}};
  for(const value of [key,'loa_'+'c'.repeat(64)]){const request=req({key:value,nonce});request.headers.set('x-forwarded-for',Math.random().toString());assert.equal((await worker.fetch(request,e)).status,200);}
  assert.deepEqual(buckets,['validate:192.0.2.1','validate:192.0.2.1']);
});
test('missing or failing limiter and absent source identity fail closed',async()=>{
  for(const limiter of [undefined,{async limit(){throw Error('private limiter failure');}},{async limit(){return {};}}]){
    const response=await worker.fetch(req(),{VALIDATION_LIMITER:limiter});
    assert.equal(response.status,503);assert.deepEqual(await response.json(),{error:'licence_service_unavailable'});
  }
  const request=req();request.headers.delete('cf-connecting-ip');assert.equal((await worker.fetch(request,env(null))).status,503);
});
