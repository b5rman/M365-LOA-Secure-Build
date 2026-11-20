import {resolve} from 'node:path';
import {assertId} from './admin-core.mjs';
export function chooseLicence(company,rows,id,expiry){
 if(id)assertId(id);
 const matching=rows.filter(r=>id?r.id===id:r.label.toLowerCase()===company.toLowerCase());
 if(matching.length>1)throw Error('Multiple company licences exist; specify -LicenceId.');
 if(!matching.length){if(id)throw Error('Licence ID not found.');return null;}
 const found=matching[0];
 assertId(found.id);
 if(found.label.toLowerCase()!==company.toLowerCase())throw Error('Licence belongs to a different company label.');
 if(found.status!=='active')throw Error('Existing company licence is not active. Reactivate it explicitly before packaging.');
 if(found.expires_at!=null && found.expires_at<=Math.floor(Date.now()/1000))throw Error('Existing company licence has expired. Use SetExpiry to renew the existing key before packaging.');
 if(expiry)throw Error('An existing key is being reused; use Manage-LoaLicence.ps1 -Action SetExpiry to change its expiry.');
 return found;
}

export function parsePackageOptions(args){
  const options={};
  for(let i=0;i<args.length;i+=2){
    const name=args[i],value=args[i+1];
    if(!['--company','--licence-id','--release-zip','--release-root','--expires-at'].includes(name)||value===undefined||Object.hasOwn(options,name))throw Error('Invalid company packaging arguments');
    options[name]=value;
  }
  return options;
}
export function inspectionArgs(options){
  return ['inspect',...['--release-root','--release-zip'].flatMap(name=>options[name]?[name,resolve(options[name])]:[])];
}
