"""Render generic maintainer documentation and validate its navigation and command blocks."""
from pathlib import Path
from html.parser import HTMLParser
import re, subprocess, sys

class ManualParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.ids=[]; self.targets=[]; self.copy_buttons=0
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if 'id' in attrs: self.ids.append(attrs['id'])
        if tag=='a' and attrs.get('href','').startswith('#'): self.targets.append(attrs['href'][1:])
        if tag=='button' and 'copy-btn' in attrs.get('class','').split(): self.copy_buttons+=1

def validate_manual(document):
    parser=ManualParser();parser.feed(document)
    if re.search(r'\{\{[A-Z0-9_]+\}\}',document): raise ValueError('Unresolved manual template token')
    if len(parser.ids)!=len(set(parser.ids)): raise ValueError('Duplicate manual section ID')
    if set(parser.targets)-set(parser.ids): raise ValueError('Broken manual navigation target')
    if not {'overview','build','company','licences','test','service','troubleshooting','reference'}<=set(parser.ids):
        raise ValueError('Missing manual section')
    if parser.copy_buttons<12: raise ValueError('Missing command copy buttons')

def main():
    root=Path(__file__).resolve().parents[1]
    # Refuse the live local workspace: the shared runner provides a clean source snapshot.
    if (root/'licence-service/client-config.json').exists() or (root/'licence-service/private').exists():
        raise RuntimeError('Run Invoke-Checks.ps1 to check manuals in an isolated source copy.')
    subprocess.run(['pwsh','-NoProfile','-File',str(root/'scripts/Initialize-Workspace.ps1')],cwd=root,check=True)
    subprocess.run([sys.executable,str(root/'render-maintainer-guide.py')],cwd=root,check=True)
    validate_manual((root/'MAINTAINER-GUIDE.html').read_text(encoding='utf-8'))
    # An existing ignored maintainer file is not overwritten by a Git update.
    maintainer=root/'MAINTAINER.md';original=maintainer.read_text(encoding='utf-8')
    legacy=re.sub(r'(?ms)^## Local Build Manager\n.*?(?=^## |\Z)','',original)
    if legacy==original:raise ValueError('Legacy manual fixture did not remove GUI section')
    try:
        maintainer.write_text(legacy,encoding='utf-8')
        subprocess.run([sys.executable,str(root/'render-maintainer-guide.py')],cwd=root,check=True)
        document=(root/'MAINTAINER-GUIDE.html').read_text(encoding='utf-8')
        validate_manual(document)
        if 'Start-BuildManager.ps1' not in document:raise ValueError('Legacy manual did not receive current GUI instructions')
        if maintainer.read_text(encoding='utf-8')!=legacy:raise ValueError('Rendering overwrote private maintainer customizations')
    finally:
        maintainer.write_text(original,encoding='utf-8')
    print('Generic and legacy manual renders, sections, links and command blocks passed.')

if __name__=='__main__':main()
