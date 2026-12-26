"""Apply mandatory online licensing to isolated Secure release builds."""
from pathlib import Path
import base64, json
from urllib.parse import urlsplit

INPUTS=['release_licence.py','licence-service/client-config.json','licence-service/native/LicenceClient.cs']
GATE='            if (!check) LicenceClient.Require(AppContext.BaseDirectory, LicenceSettings.Endpoint, LicenceSettings.PublicKey);'

def apply_licence_contract(tool,build,review_capability=None):
    review=review_capability is not None
    if review and (review_capability != {'version':1,'privateSchema':1,'module':'modules/ConsultantReview.psm1'}
                   or any(type(review_capability[k]) is not int for k in ('version','privateSchema'))):
        raise ValueError('Unsupported review capability')
    connection=('An internet connection is required for each audit, review validation and Apply.' if review
                else 'An internet connection is required when starting an audit.')
    operations='each audit, review validation and Apply' if review else 'each audit'
    config=json.loads((tool/'licence-service/client-config.json').read_text(encoding='utf-8-sig'))
    url=urlsplit(config['endpoint']); public=config['publicKeySpki']
    if config.get('version')!=1 or url.scheme!='https' or not url.hostname or url.username or url.password or url.query or url.fragment or url.path!='/v1/validate':
        raise ValueError('Invalid licence-service endpoint configuration')
    if len(base64.b64decode(public,validate=True))!=91: raise ValueError('Expected an ECDSA P-256 SPKI public key')
    client=(tool/'licence-service/native/LicenceClient.cs').read_text(encoding='utf-8-sig')
    p=build/'launcher/Program.cs'; s=p.read_text(encoding='utf-8-sig')
    def edit(old,new):
        nonlocal s
        if s.count(old)!=1:raise ValueError('Licence adapter anchor changed: '+old[:80])
        s=s.replace(old,new)
    edit('            bool check = args.Length == 1 && args[0] == "--check";', '            bool licenceCheck = args.Length == 1 && args[0] == "--licence-check";\n            bool check = args.Length == 1 && args[0] == "--check";')
    edit('&& !check && !probe)', '&& !check && !probe && !licenceCheck)')
    edit('            string pwsh = FindPowerShell();','            if (cancelled) throw new OperationCanceledException();\n'+GATE+'\n            if (licenceCheck) { Console.WriteLine("Licence valid. No audit was started."); return 0; }\n            string pwsh = FindPowerShell();')
    edit('                Console.WriteLine("--version           Print this distribution version.");','                Console.WriteLine("--licence-check     Validate LOA-Licence.key online without running an audit.");\n                Console.WriteLine("An active LOA-Licence.key beside the EXE and internet access are required for '+operations+'.");\n                Console.WriteLine("--version           Print this distribution version.");')
    s+='\n'+client+'\ninternal static class LicenceSettings { internal const string Endpoint = '+json.dumps(config['endpoint'])+'; internal const string PublicKey = '+json.dumps(public)+'; }\n'
    p.write_text(s,encoding='utf-8')
    pack=build/'pack.py'; source=pack.read_text(encoding='utf-8-sig'); anchor="files['memory-loader.ps1']="
    if source.count(anchor)!=1:raise ValueError('Fixture packaging anchor changed')
    fixture="if fixture or report_fixture:\n    # Synthetic developer fixtures alone omit the gate. No runtime override exists.\n    fixture_program=project/'Program.cs'\n    fixture_source=fixture_program.read_text(encoding='utf-8')\n    gate="+repr(GATE)+"\n    assert fixture_source.count(gate)==1\n    fixture_program.write_text(fixture_source.replace(gate,'            // Synthetic fixture: online audit licensing omitted at build time.'),encoding='utf-8')\n"
    pack.write_text(source.replace(anchor,fixture+anchor),encoding='utf-8')
    guide=build/'COLLEAGUE-README.md'
    source=guide.read_text(encoding='utf-8-sig')
    if '## Licence key required' in source:raise ValueError('Duplicate licence section')
    for section in ('run','reports','published','legacy','legacy-wait'):
        start=f'<!-- review-{section} -->'
        end=f'<!-- end-review-{section} -->'
        if source.count(start)!=1 or source.count(end)!=1 or source.index(start)>source.index(end):
            raise ValueError('Operating guide review anchor changed')
        before,body=source.split(start)
        body,after=body.split(end)
        include = not review if section.startswith('legacy') else review
        source=before+(body.strip()+'\n' if include else '')+after
    guide.write_text(source.rstrip()+'\n\n## Licence key required\n\nPlace the separately supplied `LOA-Licence.key` beside `M365-LOA.exe`. '+connection+' The key is deliberately excluded from the ZIP.\n',encoding='utf-8')
    renderer=build/'render-instructions.py'; text=renderer.read_text(encoding='utf-8-sig')
    anchor="'Run audit', 'Reports']"
    if text.count(anchor)!=1:raise ValueError('Operating guide navigation changed')
    renderer.write_text(text.replace(anchor,"'Run audit', 'Reports', 'Licence']"),encoding='utf-8')
    return {'mode':'online-every-audit','endpoint':config['endpoint'],'public_key_spki':public}
