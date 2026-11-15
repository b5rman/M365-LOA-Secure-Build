"""Run the same source-only checks locally and on GitHub; never use live service data."""
from pathlib import Path
import datetime, json, os, shutil, subprocess, sys, tempfile, time, uuid
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.check_repository import findings

class CheckFailure(RuntimeError):
    pass

def create_snapshot(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination == source or destination.is_relative_to(source):
        raise CheckFailure('Check snapshot must be outside the source workspace.')
    raw = subprocess.check_output(['git', '-C', str(source), 'ls-files', '--stage', '-z'])
    entries = []
    for entry in filter(None, raw.split(b'\0')):
        metadata, encoded = entry.split(b'\t', 1)
        mode, _, stage = metadata.split()
        name = encoded.decode('utf-8')
        path = source / name
        if mode not in (b'100644', b'100755') or stage != b'0':
            raise CheckFailure(f'Non-regular or conflicted source: {name}')
        if not path.resolve().is_relative_to(source):
            raise CheckFailure(f'Source points outside workspace: {name}')
        current = path
        while current != source:
            if current.is_symlink() or current.is_junction():
                raise CheckFailure(f'Linked source is not allowed: {name}')
            current = current.parent
        if not path.is_file():
            raise CheckFailure(f'Tracked source is missing: {name}; stage intended deletions first.')
        data = path.read_bytes()
        problems = findings(name, data)
        if problems:
            raise CheckFailure(f'{name}: {", ".join(problems)}')
        entries.append((name, data))
    contents = dict(entries)
    try:
        allowed = set(json.loads(contents['repository-files.json'].decode('utf-8-sig')))
    except (KeyError, ValueError, TypeError) as exc:
        raise CheckFailure('Invalid source manifest.') from exc
    if set(contents) != allowed:
        raise CheckFailure('Tracked files must exactly match repository-files.json; review and stage new files or deletions.')
    # Validate the whole snapshot before writing any source contents.
    destination.mkdir(parents=True, exist_ok=False)
    for name, data in entries:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    subprocess.run(['git', '-C', str(destination), 'init', '-q'], check=True)
    subprocess.run(['git', '-C', str(destination), 'config', 'core.autocrlf', 'false'], check=True)
    subprocess.run(['git', '-C', str(destination), 'add', '--', *contents], check=True, capture_output=True)
    return len(entries)

def run_stage(name, command, cwd, logs, results):
    number = len(results) + 1
    filename = f'{number:02d}-{name.replace(" ", "-")}.log'
    print(f'[{number:02d}] {name} ...', flush=True)
    start = time.monotonic()
    with (Path(logs) / filename).open('w', encoding='utf-8') as output:
        try:
            result = subprocess.run(command, cwd=cwd, stdout=output, stderr=subprocess.STDOUT,
                                    timeout=600, env={**os.environ, 'PYTHONUTF8': '1',
                                    'DOTNET_CLI_TELEMETRY_OPTOUT': '1', 'DOTNET_NOLOGO': '1'})
            code = result.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            output.write(f'Cannot complete stage: {type(exc).__name__}\n')
            code = -1
    results.append({'name': name, 'status': 'passed' if code == 0 else 'failed',
                    'exit_code': code, 'seconds': round(time.monotonic()-start, 2), 'log': filename})
    print(f'     {results[-1]["status"].upper()} ({results[-1]["seconds"]}s)', flush=True)
    if code != 0:
        raise CheckFailure(f'{name} failed. Log: {Path(logs) / filename}')

def main():
    if sys.platform != 'win32' or sys.version_info < (3, 12):
        print('Use Windows and Python 3.12 or newer.', file=sys.stderr)
        return 1
    root = Path(__file__).resolve().parents[1]
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    logs = root / 'checks' / 'runs' / (stamp + '-' + uuid.uuid4().hex[:8])
    # Refuse redirection of diagnostic output through local junctions/symlinks.
    for path in [root/'checks', root/'checks/runs']:
        if path.is_symlink() or path.is_junction():
            raise CheckFailure('Check log directories must not be links.')
    logs.mkdir(parents=True)
    report = {'started_at': stamp, 'status': 'failed', 'stages': []}
    print(f'Secure checks: temporary source-only copy; logs: {logs}', flush=True)
    try:
        for tool in ['git', 'node', 'pwsh', 'dotnet']:
            if not shutil.which(tool):
                raise CheckFailure(f'Missing prerequisite: {tool}. See README.md.')
        report['versions'] = {'python': sys.version.split()[0]}
        for tool, args in [('git',['--version']), ('node',['--version']), ('pwsh',['-NoProfile','-Command','$PSVersionTable.PSVersion.ToString()']), ('dotnet',['--version'])]:
            report['versions'][tool] = subprocess.check_output([tool,*args], text=True).strip()
        with tempfile.TemporaryDirectory(prefix='loa-secure-checks-') as scratch:
            snapshot = Path(scratch) / 'source'
            report['source_files'] = create_snapshot(root, snapshot)
            python = sys.executable
            stages = [
                ('publication guard self-tests', [python,'scripts/check_repository.py','--self-test']),
                ('publication guard', [python,'scripts/check_repository.py']),
                ('source syntax', [python,'scripts/check_syntax.py']),
                ('release and runner tests', [python,'-B','-m','unittest','test_secure_release','test_source_compatibility','test_release_licence','test_live_gate','test_checks','test_runner_refresh']),
                ('Build Manager controller tests', [python,'-B','-m','unittest','test_builder']),
                ('Build Manager UI tests', ['pwsh','-NoProfile','-STA','-File','builder/Test-Ui.ps1']),
                ('launcher compile tests', [python,'-B','-m','unittest','test_launcher_compile']),
                ('service tests', ['node','--test', *[p.relative_to(snapshot).as_posix() for p in sorted((snapshot/'licence-service/test').glob('*.test.mjs'))]]),
                ('packaging tests', [python,'-B','-m','unittest','discover','-s','licence-service','-p','test_company_package.py']),
                ('native test fixtures', ['node','licence-service/test/make-native-vectors.mjs']),
                ('native licence checks', ['dotnet','run','--project','licence-service/native-tests/NativeTests.csproj','--configuration','Release','--','licence-service/native-tests/vectors.json']),
                ('manual generation', [python,'scripts/check_manual.py']),
            ]
            for name, command in stages:
                run_stage(name, command, snapshot, logs, report['stages'])
        report['status'] = 'passed'
    except (CheckFailure, subprocess.SubprocessError, OSError) as exc:
        report['error'] = str(exc)
        print(f'FAILED: {exc}', file=sys.stderr, flush=True)
    finally:
        (logs/'summary.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
        print(f'{report["status"].upper()}: {sum(s["status"] == "passed" for s in report["stages"])} stages passed. Summary: {logs / "summary.json"}', flush=True)
    return 0 if report['status'] == 'passed' else 1

if __name__ == '__main__':
    raise SystemExit(main())
