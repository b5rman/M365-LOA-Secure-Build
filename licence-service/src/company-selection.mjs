import {assertId} from './admin-core.mjs';
export function chooseLicence(company,rows,id,expiry){
 if(id)assertId(id);
 const matching=rows.filter(r=>id?r.id===id:r.label.toLowerCase()===company.toLowerCase());
 if(matching.length>1)throw Error('Multiple company licences exist; specify -LicenceId.');
 if(!matching.length){if(id)throw Error('Licence ID not found.');return null;}
 const found=matching[0];
 if(found.label.toLowerCase()!==company.toLowerCase())throw Error('Licence belongs to a different company label.');
 if(found.status!=='active')throw Error('Existing company licence is not active. Reactivate it explicitly before packaging.');
 if(found.expires_at!=null && found.expires_at<=Math.floor(Date.now()/1000))throw Error('Existing company licence has expired. Use SetExpiry to renew the existing key before packaging.');
 if(expiry)throw Error('An existing key is being reused; use Manage-LoaLicence.ps1 -Action SetExpiry to change its expiry.');
 return found;
}
