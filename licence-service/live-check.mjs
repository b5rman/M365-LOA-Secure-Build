import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {join} from 'node:path';
import {randomBytes} from 'node:crypto';
import assert from 'node:assert/strict';
import {root,query} from './src/local-tools.mjs';
import {newLicence,issueSql,statusSql} from './src/admin-core.mjs';
const config=JSON.parse(readFileSync(join(root,'client-config.json'),'utf8'));
const publicKey=await crypto.subtle.importKey('spki',Buffer.from(config.publicKeySpki,'base64'),{name:'ECDSA',namedCurve:'P-256'},false,['verify']);
const l=newLicence('AUTOMATED VERIFICATION — revoke after test');
const evidence={startedAt:new Date().toISOString(),endpoint:config.endpoint,licenceId:l.id,checks:[]};
async function check(key,expected){const nonce=randomBytes(32).toString('hex');const response=await fetch(config.endpoint,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({key,nonce}),signal:AbortSignal.timeout(15000),redirect:'error'});assert.equal(response.status,200);assert.equal(response.headers.get('cache-control'),'no-store');const envelope=await response.json();assert.equal(await crypto.subtle.verify({name:'ECDSA',hash:'SHA-256'},publicKey,Buffer.from(envelope.signature,'base64url'),Buffer.from(envelope.payload,'base64url')),true);const data=JSON.parse(Buffer.from(envelope.payload,'base64url'));assert.equal(data.nonce,nonce);assert.equal(data.status,expected);evidence.checks.push(expected);console.log('Verified: '+expected);}
let created=false;
try{query(issueSql(l));created=true;await check(l.key,'active');query(statusSql(l.id,'revoked'));await check(l.key,'revoked');query(statusSql(l.id,'active'));await check(l.key,'active');query(`UPDATE licences SET expires_at=1 WHERE id='${l.id}';`);await check(l.key,'expired');await check('loa_'+randomBytes(32).toString('hex'),'invalid');evidence.passed=true;}
finally{if(created){query(statusSql(l.id,'revoked'));evidence.finalStatus='revoked';}mkdirSync(join(root,'docs/verification'),{recursive:true});writeFileSync(join(root,'docs/verification/live-verification.json'),JSON.stringify(evidence,null,2));}
