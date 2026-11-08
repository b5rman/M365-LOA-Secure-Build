"""Parse every tracked Python, JavaScript and PowerShell source without executing it."""
from pathlib import Path
import ast, subprocess, textwrap
root = Path(__file__).resolve().parents[1]
files = subprocess.check_output(['git','ls-files','-z'], cwd=root).decode().split('\0')
counts = {'Python': 0, 'JavaScript': 0}
for name in filter(None, files):
    path = root/name
    if path.suffix == '.py':
        source = path.read_text(encoding='utf-8-sig')
        # This maintained asset is a method inserted into the launcher test class.
        if name == 'release-assets/launcher-unicode-test.py':
            source = textwrap.dedent(source)
        ast.parse(source, filename=name)
        counts['Python'] += 1
    elif path.suffix in ('.js','.mjs'):
        subprocess.run(['node','--check',str(path)], check=True)
        counts['JavaScript'] += 1
subprocess.run(['pwsh','-NoProfile','-File',str(root/'scripts/check_syntax.ps1')], cwd=root, check=True)
print('Syntax passed:', counts)
