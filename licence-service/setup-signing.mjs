import {existsSync,writeFileSync,renameSync} from 'node:fs';
import {join} from 'node:path';
import {root,wrangler} from './src/local-tools.mjs';
import {assertNewSigningSecret} from './src/signing-setup.mjs';
const endpoint=process.argv[2];
if(!endpoint || new URL(endpoint).protocol!=='https:' || !endpoint.endsWith('/v1/validate'))throw Error('Provide the HTTPS validation URL.');
const file=join(root,'client-config.json');
if(existsSync(file))throw Error('Signing configuration already exists. Rotation requires an explicit migration and new EXE.');
assertNewSigningSecret(wrangler);
const keys=await crypto.subtle.generateKey({name:'ECDSA',namedCurve:'P-256'},true,['sign','verify']);
const publicKey=Buffer.from(await crypto.subtle.exportKey('spki',keys.publicKey)).toString('base64');
const privateJwk=JSON.stringify(await crypto.subtle.exportKey('jwk',keys.privateKey));
// Private material travels through stdin, never argv or output; Wrangler encrypts it as a Worker secret.
const pending=file+'.pending';
writeFileSync(pending,JSON.stringify({version:1,endpoint,publicKeySpki:publicKey},null,2),{flag:'wx'});
wrangler(['secret','put','SIGNING_JWK'],privateJwk);
renameSync(pending,file);
console.log('Signing secret installed. Public client configuration saved to '+file);
