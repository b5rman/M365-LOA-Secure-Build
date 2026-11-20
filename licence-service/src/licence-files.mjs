import {closeSync, lstatSync, mkdirSync, openSync, readFileSync, rmSync, rmdirSync, writeFileSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';

export function rejectLinks(path) {
  for (let entry = resolve(path); ; entry = dirname(entry)) {
    if (lstatSync(entry, {throwIfNoEntry:false})?.isSymbolicLink()) {
      throw Error('Refusing to clean a linked package path.');
    }
    if (entry === dirname(entry)) break;
  }
}

function checkPackage(folder, packagesRoot) {
  if (dirname(resolve(folder)) !== resolve(packagesRoot)) throw Error('Invalid package folder.');
  rejectLinks(folder);
}

export function reservePackageFolder(folder, packagesRoot) {
  checkPackage(folder,packagesRoot);
  mkdirSync(packagesRoot,{recursive:true});
  mkdirSync(folder);
}

export function discardUnpublishedPackage(folder, packagesRoot) {
  checkPackage(folder, packagesRoot);
  rmSync(folder, {recursive:true, force:true});
}

export function removePackageVerification(folder, packagesRoot) {
  checkPackage(folder, packagesRoot);
  const verification = join(folder, 'verification');
  rejectLinks(verification);
  if (!lstatSync(verification, {throwIfNoEntry:false})) return;
  for (const name of ['M365-LOA.exe', 'LOA-Licence.key']) {
    rmSync(join(verification, name), {force:true});
  }
  try {rmdirSync(verification);} catch(error) {if(error.code!=='ENOTEMPTY') throw error;}
}

import {assertId, deleteSql, deletedLicenceByIdSql, issueSql, licenceByIdSql, statusSql} from './admin-core.mjs';

function lookup(query, sql) {
  return query(sql).flatMap(statement => statement.results || []);
}

function checkedLicencePaths(directory, id, environment) {
  assertId(id);
  rejectLinks(directory);
  const key = join(directory,id+'.key');
  const meta = join(directory,id+'.json');
  for (const path of [key,meta]) {
    const stat=lstatSync(path,{throwIfNoEntry:false});
    if (stat && !stat.isFile()) throw Error('Refusing to delete a linked licence file.');
  }
  if (lstatSync(key,{throwIfNoEntry:false}) && !lstatSync(meta,{throwIfNoEntry:false})) {
    throw Error('Missing licence metadata. Confirm key ownership before cleanup.');
  }
  if (lstatSync(meta,{throwIfNoEntry:false})) {
    const saved=JSON.parse(readFileSync(meta,'utf8'));
    if (saved.id!==id || saved.environment!==environment) throw Error('Licence metadata mismatch.');
  }
  return [key,meta];
}

export function removeLicenceFiles(directory,id,environment) {
  for(const path of checkedLicencePaths(directory,id,environment)) rmSync(path,{force:true});
}

export function publishIssuedLicence(directory, licence, query, environment='remote') {
  const sql=issueSql(licence);
  rejectLinks(directory);
  const keyFile=join(directory,licence.id+'.key');
  const metadata={id:licence.id,label:licence.label,expiresAt:licence.expiresAt,keyFile,environment};
  const created=[];
  try {
    for (const [path,value] of [[keyFile,licence.key+'\n'],[join(directory,licence.id+'.json'),JSON.stringify(metadata,null,2)]]) {
      const fd=openSync(path,'wx',0o600);
      created.push(path);
      try {writeFileSync(fd,value);} finally {closeSync(fd);}
    }
  } catch(error) {
    for (const path of created) rmSync(path,{force:true});
    throw error;
  }

  try {query(sql);}
  catch(error) {
    let rows;
    try {rows=lookup(query,licenceByIdSql(licence.id));}
    catch {throw Error('Issuance unconfirmed. Private key retained for licence '+licence.id,{cause:error});}
    if (rows.length===1 && rows[0].key_hash===licence.keyHash && rows[0].status==='active') return keyFile;
    if (!rows.length && error.confirmedRejection===true) {
      removeLicenceFiles(directory,licence.id,environment);
      throw error;
    }
    throw Error('Issuance unconfirmed. Private key retained for licence '+licence.id,{cause:error});
  }
  return keyFile;
}

export function rollbackFreshLicence(id, query, directory) {
  const rows=lookup(query,statusSql(id,'revoked'));
  if(rows.length!==1 || rows[0].id!==id || rows[0].status!=='revoked') throw Error('Revocation unconfirmed.');
  // Retire the unpublished issuance before removing its only reusable key.
  deleteLicence(directory,id,query,'remote');
}

export function deleteLicence(directory,id,query,environment) {
  checkedLicencePaths(directory,id,environment);
  const rows=lookup(query,deleteSql(id));
  // A previous delete may have committed before the local files could be removed.
  const archived=rows.length ? rows : lookup(query,deletedLicenceByIdSql(id));
  if(archived.length!==1 || archived[0].id!==id) throw Error('Licence not found or not revoked. Revoke it first; no licence deleted.');
  removeLicenceFiles(directory,id,environment);
  return archived[0];
}
