import {randomBytes,randomUUID,createHash} from 'node:crypto';
const quote=value=>"'"+value.replaceAll("'","''")+"'";
export function assertId(id){if(!/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(id||''))throw Error('Expected a licence UUID.');}
export function newLicence(label,expiry){
  if(typeof label!=='string'||!label.trim()||label.length>200||/[\x00-\x1f\x7f]/.test(label))throw Error('Label must be 1–200 characters without control characters.');
  const expiresAt=expiry?parseExpiry(expiry):null;
  const key='loa_'+randomBytes(32).toString('hex');
  return {id:randomUUID(),label:label.trim(),key,keyHash:createHash('sha256').update(key).digest('hex'),expiresAt,now:Math.floor(Date.now()/1000)};
}
export function issueSql(l){assertId(l.id);if(!/^[a-f0-9]{64}$/.test(l.keyHash))throw Error('Invalid key hash');return `INSERT INTO licences(id,key_hash,label,status,expires_at,created_at,updated_at) VALUES(${quote(l.id)},${quote(l.keyHash)},${quote(l.label)},'active',${l.expiresAt??'NULL'},${l.now},${l.now});\nINSERT INTO licence_events(licence_id,action,occurred_at) VALUES(${quote(l.id)},'issued',${l.now});`;}
export function statusSql(id,status){assertId(id);if(!['active','revoked'].includes(status))throw Error('Invalid status');const now=Math.floor(Date.now()/1000);return `UPDATE licences SET status=${quote(status)},updated_at=${now} WHERE id=${quote(id)};\nINSERT INTO licence_events(licence_id,action,occurred_at) SELECT id,${quote(status)},${now} FROM licences WHERE id=${quote(id)};\nSELECT id,label,status,expires_at FROM licences WHERE id=${quote(id)};`;}

export function parseExpiry(expiry){
 if(typeof expiry!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(expiry))throw Error('Use UTC expiry YYYY-MM-DDTHH:mm:ssZ.');
 const ms=Date.parse(expiry);
 if(!Number.isFinite(ms)||new Date(ms).toISOString().replace('.000Z','Z')!==expiry||ms<=Date.now())throw Error('Expiry must be a valid future UTC date.');
 return ms/1000;
}
export function setExpirySql(id,expiry){
 assertId(id);const value=expiry===null?null:parseExpiry(expiry),now=Math.floor(Date.now()/1000);
 return `UPDATE licences SET expires_at=${value??'NULL'},updated_at=${now} WHERE id=${quote(id)};
INSERT INTO licence_events(licence_id,action,occurred_at) SELECT id,${quote('expiry:'+(expiry??'none'))},${now} FROM licences WHERE id=${quote(id)};
SELECT id,label,status,expires_at FROM licences WHERE id=${quote(id)};`;
}
export function deleteSql(id){assertId(id);return `DELETE FROM licences WHERE id=${quote(id)} AND status='revoked' RETURNING id,label,'deleted' AS status;`;}

export function licenceByIdSql(id) {
  assertId(id);
  return `SELECT id,label,status,key_hash,expires_at FROM licences WHERE id=${quote(id)};`;
}

export function setExpiryUnixSql(id, unix) {
  assertId(id);
  if (!Number.isSafeInteger(unix) || unix < 0) throw Error('Expected non-negative Unix seconds.');
  return `UPDATE licences SET expires_at=${unix} WHERE id=${quote(id)};`;
}

export function deletedLicenceByIdSql(id) {
  assertId(id);
  return `SELECT id,label,'deleted' AS status FROM deleted_licences WHERE id=${quote(id)};`;
}
