import {lstatSync, rmSync, rmdirSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';

function rejectLinks(path) {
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
  rmdirSync(verification);
}
