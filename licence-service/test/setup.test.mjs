import {test} from 'node:test';
import assert from 'node:assert/strict';
import {assertNewSigningSecret} from '../src/signing-setup.mjs';
test('missing local config cannot overwrite an existing remote signing key',()=>{let calls=[];assert.throws(()=>assertNewSigningSecret(args=>{calls.push(args);return JSON.stringify([{name:'SIGNING_JWK',type:'secret_text'}]);}),/already exists/);assert.deepEqual(calls,[['secret','list']]);});
test('empty secret inventory permits first setup and malformed inventory fails',()=>{assert.doesNotThrow(()=>assertNewSigningSecret(()=> '[]'));assert.throws(()=>assertNewSigningSecret(()=> '{}'));assert.throws(()=>assertNewSigningSecret(()=> 'bad'));});
