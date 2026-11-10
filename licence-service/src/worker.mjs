// LOA licence service. No administrative endpoints or customer audit data.
const headers={'content-type':'application/json','cache-control':'no-store','x-content-type-options':'nosniff'};
const json=(value,status=200,extra={})=>new Response(JSON.stringify(value),{status,headers:{...headers,...extra}});
const b64=bytes=>btoa(String.fromCharCode(...new Uint8Array(bytes))).replaceAll('+','-').replaceAll('/','_').replace(/=+$/,'');
async function bodyText(request) {
  if(Number(request.headers.get('content-length'))>2048)throw new RangeError();
  if(!request.body)return '';
  const reader=request.body.getReader();let size=0;const chunks=[];
  try {while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>2048){await reader.cancel();throw new RangeError();}chunks.push(value);}}
  finally {reader.releaseLock();}
  const bytes=new Uint8Array(size);let offset=0;for(const part of chunks){bytes.set(part,offset);offset+=part.length;}return new TextDecoder('utf-8',{fatal:true}).decode(bytes);
}
export default {
  async fetch(request,env) {
    const path=new URL(request.url).pathname;
    if(path==='/health' && request.method==='GET')return json({service:'loa-licence-service',version:1});
    if(path!=='/v1/validate')return json({error:'not_found'},404);
    if(request.method!=='POST')return json({error:'method_not_allowed'},405);
    if(!/^application\/json(?:\s*;|$)/i.test(request.headers.get('content-type')||''))return json({error:'json_required'},415);
    let input;
    try {input=JSON.parse(await bodyText(request));}
    catch(error){return json({error:error instanceof RangeError?'body_too_large':'invalid_request'},error instanceof RangeError?413:400);}
    if(!input || Object.keys(input).length!==2 || typeof input.key!=='string' || typeof input.nonce!=='string' || !/^loa_[a-f0-9]{64}$/.test(input.key) || !/^[a-f0-9]{64}$/.test(input.nonce))return json({error:'invalid_request'},400);
    try {
      // Cloudflare supplies this header at ingress. Do not use caller-controlled
      // X-Forwarded-For or licence keys (an attacker can rotate those freely).
      const ip=request.headers.get('cf-connecting-ip');
      if(!ip)throw new Error('Missing source identity');
      const limited=await env.VALIDATION_LIMITER.limit({key:'validate:'+ip});
      if(limited?.success===false)return json({error:'too_many_requests'},429,{'retry-after':'60'});
      if(limited?.success!==true)throw new Error('Limiter unavailable');
      const keyHash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(input.key))),v=>v.toString(16).padStart(2,'0')).join('');
      // Default D1 binding reads primary, with no Sessions/read-replication or cache.
      const row=await env.DB.prepare('SELECT status, expires_at FROM licences WHERE key_hash = ?').bind(keyHash).first();
      const now=Math.floor(Date.now()/1000);
      let status='invalid';
      if(row?.status==='revoked')status='revoked';
      else if(row?.status==='active')status=row.expires_at!=null && (!Number.isSafeInteger(row.expires_at)||row.expires_at<=now)?'expired':'active';
      const payload=new TextEncoder().encode(JSON.stringify({version:1,nonce:input.nonce,keyHash,status,issuedAt:now,expiresAt:now+60}));
      const privateKey=await crypto.subtle.importKey('jwk',JSON.parse(env.SIGNING_JWK),{name:'ECDSA',namedCurve:'P-256'},false,['sign']);
      const signature=await crypto.subtle.sign({name:'ECDSA',hash:'SHA-256'},privateKey,payload);
      return json({payload:b64(payload),signature:b64(signature)});
    } catch {return json({error:'licence_service_unavailable'},503);}
  }
};
