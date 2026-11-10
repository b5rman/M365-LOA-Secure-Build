"""Compile the real launcher with synthetic resources; never load private build inputs."""
from pathlib import Path
import shutil, subprocess

def compile_launcher(source, work):
    source,work=Path(source),Path(work)
    work.mkdir(parents=True,exist_ok=False)
    for name in ['Program.cs','Launcher.csproj']:
        shutil.copyfile(source/'launcher'/name,work/name)
    (work/'BuildInfo.cs').write_text('internal static class BuildInfo { internal static readonly byte[] Key = new byte[32]; internal const int FileCount = 0; }',encoding='utf-8')
    (work/'payload.bin').write_bytes(b'Synthetic compile-only payload')
    (work/'bootstrap.ps1').write_text("throw 'Synthetic compile-only bootstrap'",encoding='utf-8')
    result=subprocess.run(['dotnet','build',str(work/'Launcher.csproj'),'-c','Release','-p:PublishAot=false','-p:SelfContained=false','--output',str(work/'publish')],cwd=work,capture_output=True,text=True,timeout=180)
    if result.returncode:
        raise RuntimeError('Launcher compilation failed\n'+result.stdout+result.stderr)
    return work/'publish/M365-LOA.dll'
