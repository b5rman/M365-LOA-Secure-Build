"""Run the selected source exporter and independently verify its output."""
from pathlib import Path
import hashlib, os, re, subprocess
from source_compatibility import no_links, parse_json, safe_path


def export_runtime(source,destination,exporter,manifest,mode,expected,pwsh=None):
    source=Path(source).absolute();destination=Path(destination).absolute()
    for p in (source,destination,Path(exporter).absolute(),Path(manifest).absolute()):no_links(p)
    if mode not in ('Disk','Memory','MemoryTests'):raise ValueError('Unsupported export mode')
    if source==destination or source.is_relative_to(destination) or destination.is_relative_to(source):raise ValueError('Runtime export must not overlap its source')
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):raise ValueError('Runtime export destination must be empty')
    executable = pwsh or os.environ.get('LOA_BUILD_PWSH', 'pwsh')
    result=subprocess.run([executable,'-NoProfile','-NonInteractive','-File',str(exporter),'-SourceRoot',str(source),'-OutputDirectory',str(destination),'-Mode',mode,'-ContractPath',str(manifest)],capture_output=True,text=True,encoding='utf-8',errors='strict',timeout=180,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    if result.returncode:raise ValueError('Source runtime export failed: '+result.stderr.strip()[-2000:])
    row=parse_json(result.stdout)
    if not isinstance(row,dict) or type(row.get('schemaVersion')) is not int or row['schemaVersion']!=1 or row.get('mode')!=mode or not isinstance(row.get('files'),dict):raise ValueError('Invalid source runtime export receipt')
    files=row['files']
    if set(files)!=set(expected):raise ValueError('Runtime export membership mismatch')
    actual=set()
    no_links(destination)
    for base,dirs,names in os.walk(destination,followlinks=False):
        for name in dirs+names:no_links(Path(base)/name)
        actual.update((Path(base)/n).relative_to(destination).as_posix() for n in names)
    if actual!=set(expected):raise ValueError('Runtime export contains missing or unexpected files')
    for name,digest in files.items():
        safe_path(name)
        if not isinstance(digest,str) or not re.fullmatch('[0-9a-fA-F]{64}',digest) or hashlib.sha256((destination/name).read_bytes()).hexdigest()!=digest.lower():raise ValueError('Runtime export hash mismatch: '+name)
        if mode=='Disk' and (source/name).read_bytes()!=(destination/name).read_bytes():raise ValueError('Disk runtime export changed source bytes: '+name)
    if type(row.get('scenarioCount')) is not int or row['scenarioCount']!=sum(n.startswith('scenarios/') for n in expected):raise ValueError('Runtime export scenario count mismatch')
    row['files']={name:digest.lower() for name,digest in files.items()}
    return row
