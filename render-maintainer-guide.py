"""Render the single private maintainer manual."""
from pathlib import Path
import hashlib,html,re,runpy,sys,json
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'test-deps'))
from markdown_it import MarkdownIt

def block(source,heading,level=2):
    marker='#'*level+' '+heading+'\n'
    if source.count(marker)!=1:raise ValueError('Manual source heading changed: '+heading)
    return re.split(r'^#{1,'+str(level)+r'} ',source.split(marker,1)[1],maxsplit=1,flags=re.M)[0].strip()

def render():
    maintainer=(ROOT/'MAINTAINER.md').read_text(encoding='utf-8-sig')
    licence=(ROOT/'licence-service/README.md').read_text(encoding='utf-8-sig')
    old={s[0]:s[3] for s in runpy.run_path(str(ROOT/'docs/manuals/release-content.py'))['release_sections'](maintainer)}
    issue=block(licence,'Issue a company key')
    standalone=block(issue,'Issue a standalone key instead',3)
    company=block(issue,'Send one company-specific ZIP',3)
    manager_source=maintainer if '## Local Build Manager\n' in maintainer else (ROOT/'docs/templates/MAINTAINER.md').read_text(encoding='utf-8-sig')
    sections=[
        ('manager','Build Manager','Use the local Build Manager',block(manager_source,'Local Build Manager')),
        ('build','Build release','Build a new Secure release','### Prepare the tested source\n\n'+old['prepare']+'\n\n### Find the commit SHA and build\n\n'+old['build']+'\n\n### What the release command does\n\n'+old['pipeline']),
        ('company','Company ZIP','Create one ZIP to send to a company',company+'\n\n### The reusable base release\n\n'+old['zip']),
        ('licences','Licence keys','Issue, renew, revoke, reactivate and delete keys','### Issue a standalone key\n\n'+standalone+'\n\n### Manage existing keys\n\n'+block(licence,'Manage existing keys')),
        ('test','Check licence','Test the EXE without running an audit',block(licence,'Test the EXE without an audit')),
        ('service','Cloudflare','Maintain the licence service','### Your service\n\n'+block(licence,'Your service')+'\n\n### Authentication and maintenance\n\n'+block(licence,'Connection and maintenance')+'\n\n### Release behaviour and limits\n\n'+block(licence,'Releases and limits')),
        ('troubleshooting','Troubleshooting','Resolve a build, packaging or licence problem',old['troubleshooting']+r'''

### Company packaging and licence checks

| Message | Next action |
| --- | --- |
| Cloudflare error 7403: account not valid or not authorized | Follow the numbered access checklist under [Cloudflare](#service): check account, run the read-only database query, reauthorize only if needed, then retry packaging. |
| Release receipt does not match ZIP | The base ZIP changed after verification. Preserve it and use an unchanged verified release; do not add a key to the generic ZIP manually. |
| Multiple company licences exist | Run List and select the intended key with `-LicenceId`. |
| Company licence is revoked or expired | Use SetExpiry to renew an expired key and Reactivate to restore a revoked key. Expiry changes keep the same key. |
| Licence not found or not revoked when deleting | Revoke first, then Delete with -ConfirmDelete. Use List -IncludeDeleted to check whether a previous deletion already succeeded. |
| Local key does not match or is missing | Restore the correct private key file or issue a replacement explicitly. Never use another company's key. |
| Licence service unavailable | Check internet access and the Cloudflare service. Strict online validation blocks new audits until access returns. |
| Licence response could not be verified | Check the computer clock and that the EXE matches the service's public signing key. |

See [Licence keys](#licences) for status commands and [Cloudflare](#service) for authentication and recovery notes.
'''),
        ('reference','GitHub & backups','GitHub, private backups and workspace maintenance',old['reference'])
    ]
    md=MarkdownIt('commonmark',{'html':False}).enable('table')
    intro=r'''
**One private manual for the full maintenance workflow:** build a verified Secure release, create a company ZIP, then manage that company's licence.

1. **Source updated?** Start with [Build release](#build) to find the tested commit and rebuild the EXE.
2. **Ready to deliver?** Use [Company ZIP](#company) to package the EXE and the company's key into one file.
3. **Need to change access?** Use [Licence keys](#licences) to list, revoke or reactivate a key.
4. **Changed the tooling or private files?** Use [GitHub & backups](#reference) to save source changes and protect the private recovery files.

The separate **auditor guide is `INSTRUCTIONS.html` inside the customer ZIP**. It explains setup and running LOA. This maintainer manual stays on the private build machine and is not included in customer packages.

Copy buttons copy commands only; run them yourself in **PowerShell 7**. No command runs when you open this manual.
'''
    content=['<section class="card intro" id="overview" aria-label="Overview">'+md.render(intro)+'</section>']
    nav=['<a class="tab-btn active" href="#overview" aria-current="location">Overview</a>']
    for i,(ident,label,title,body) in enumerate(sections,1):
        content.append(f'<section class="card guide-section" id="{ident}" aria-labelledby="heading-{ident}"><div class="section-step">SECTION {i:02d}</div><h2 id="heading-{ident}">{html.escape(title)}</h2>{md.render(body)}</section>')
        nav.append(f'<a class="tab-btn" href="#{ident}">{html.escape(label)}</a>')
    body=''.join(content)
    def code(match):
        language,value=match.groups();command=language=='powershell'
        return '<div class="code-block"><div class="code-toolbar"><span>'+('PowerShell 7' if command else 'Example')+'</span>'+('<button class="copy-btn" type="button">Copy commands</button>' if command else '')+'</div><pre tabindex="0"><code class="language-'+html.escape(language)+'">'+value+'</code></pre></div>'
    body=re.sub(r'<pre><code class="language-([^"]+)">([\s\S]*?)</code></pre>',code,body)
    body=body.replace('<table>','<div class="table-wrap" role="region" aria-label="Reference table" tabindex="0"><table>').replace('</table>','</table></div>')
    brand=json.loads((ROOT/'docs/manuals/brand-assets.json').read_text(encoding='utf-8'))
    theme,logo=brand['theme'],brand['logo']
    document=(ROOT/'instructions-template.html').read_text(encoding='utf-8-sig')
    document=document.replace('Generated from COLLEAGUE-README.md','Private maintainer guide; generated from maintained local sources')
    document=document.replace('M365 LOA — Operating instructions','M365 LOA — Maintainer manual').replace('Operating instructions','Private maintainer manual')
    document=document.replace('Set up the customer, run the audit and open the final reports.','Build releases, deliver company ZIPs and manage licence access.')
    document=document.replace('loa-instructions-theme','loa-maintainer-guide-theme')
    cards=[('build','Build','Tested commit','One verified release command'),('company','Deliver','Company ZIP','EXE and company key together'),('licences','Control','Licence keys','Issue, renew and manage access'),('test','Verify','Licence check','No tenant audit required')]
    kpis='<div class="kpis" aria-label="Maintenance at a glance">'+''.join(f'<a class="kpi good" href="#{target}"><span class="label">{label}</span><span class="value">{value}</span><span class="sub">{sub}</span></a>' for target,label,value,sub in cards)+'</div>'
    document,count=re.subn(r'<div class="kpis" aria-label="Setup at a glance">[\s\S]*?</div>\s*</div></header>',kpis+'\n</div></header>',document)
    if count!=1:raise ValueError('Manual header template changed')
    values={'FONTS':(ROOT/'instructions-fonts.css').read_text(encoding='utf-8'),'THEME_TOKENS':theme,'LOGO':logo,'TITLE':'Secure maintainer manual','NAVIGATION':''.join(nav),'CONTENT':body,'README_SHA256':hashlib.sha256((maintainer+licence).encode()).hexdigest()}
    for key,value in values.items():document=document.replace('{{'+key+'}}',value)
    if re.search(r'\{\{[A-Z0-9_]+\}\}',document):raise ValueError('Unresolved manual template token')
    target=ROOT/'MAINTAINER-GUIDE.html';target.write_text(document,encoding='utf-8',newline='\n')
    print(f'Created {target}: {len(sections)} sections, {body.count("Copy commands")} copy buttons.')
    return target

if __name__=='__main__':render()
