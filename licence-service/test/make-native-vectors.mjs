import {writeFileSync,mkdirSync,readFileSync} from 'node:fs';
import {join} from 'node:path';
import {root} from '../src/local-tools.mjs';
const keys=await crypto.subtle.generateKey({name:'ECDSA',namedCurve:'P-256'},true,['sign','verify']);
const now=Math.floor(Date.now()/1000),nonce='b'.repeat(64),keyHash='c'.repeat(64);
const payload={version:1,nonce,keyHash,status:'active',issuedAt:now,expiresAt:now+60};
async function envelope(p){const bytes=Buffer.from(JSON.stringify(p));const signature=Buffer.from(await crypto.subtle.sign({name:'ECDSA',hash:'SHA-256'},keys.privateKey,bytes));return JSON.stringify({payload:bytes.toString('base64url'),signature:signature.toString('base64url')});}
const good=await envelope(payload);const cases=[{name:'valid cross-language signature',accepted:true,envelope:good}];
for(const [name,change] of Object.entries({revoked:{status:'revoked'},expiredLicence:{status:'expired'},unknown:{status:'invalid'},wrongNonce:{nonce:'d'.repeat(64)},wrongKey:{keyHash:'e'.repeat(64)},expiredResponse:{issuedAt:now-200,expiresAt:now-140},futureResponse:{issuedAt:now+200,expiresAt:now+260},excessiveLifetime:{expiresAt:now+600},wrongVersion:{version:2},unknownStatus:{status:'ok'}}))cases.push({name,accepted:false,envelope:await envelope({...payload,...change})});
const tamper=JSON.parse(good);tamper.payload=Buffer.from(JSON.stringify({...payload,status:'revoked'})).toString('base64url');cases.push({name:'tampered signed payload',accepted:false,envelope:JSON.stringify(tamper)});
for(const text of ['{}','{','x'.repeat(9000),JSON.stringify({payload:'!',signature:'!'})])cases.push({name:'invalid envelope '+cases.length,accepted:false,envelope:text});
mkdirSync(join(root,'native-tests'),{recursive:true});writeFileSync(join(root,'native-tests/vectors.json'),JSON.stringify({publicKey:Buffer.from(await crypto.subtle.exportKey('spki',keys.publicKey)).toString('base64'),now,nonce,keyHash,cases},null,2));
const source=readFileSync(join(root,'native/LicenceClient.cs'),'utf8');
const anchor='new System.Net.Http.HttpClient(handler)';
if(source.split(anchor).length!==2)throw Error('Native transport test injection anchor changed');
// Test build only: the shipped source has no injectable transport or runtime bypass.
writeFileSync(join(root,'native-tests/LicenceClient.test.cs'),source.replace(anchor,'new System.Net.Http.HttpClient(TestTransport.Current ?? handler)'));
