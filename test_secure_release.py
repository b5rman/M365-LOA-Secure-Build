from pathlib import Path
import json, subprocess, tempfile, unittest, zipfile
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import secure_release as release

class ReleaseTests(unittest.TestCase):
    def test_build_ignores_old_preview_and_unrelated_hosts(self):
        installations = self.root/'PowerShell'
        versions = {'7': '7.6.4', '7.7': '7.7.0', '8.0': '8.0.0-preview.1',
                    'Scripts': '12.0.0'}
        for folder in versions:
            path = installations/folder/'pwsh.exe'
            path.parent.mkdir(parents=True)
            path.touch()
        def probe(command, **kwargs):
            folder = Path(command[0]).parent.name
            self.assertNotEqual(folder, 'Scripts')
            self.assertEqual(command[-1], release.POWERSHELL_PROBE)
            self.assertEqual(kwargs['stdout'], subprocess.DEVNULL)
            self.assertLessEqual(kwargs['timeout'], 10)
            return subprocess.CompletedProcess(command, 77 if versions[folder] in ('7.7.0', '7.8.1') else 1)
        with patch.object(release.subprocess, 'run', side_effect=probe):
            self.assertEqual(release.select_build_powershell(installations), installations/'7.7/pwsh.exe')
            versions['7.7'] = '7.7.0-rc.2'
            with self.assertRaisesRegex(release.ReleaseError, '7.7'):
                release.select_build_powershell(installations)
            versions['7'] = '7.8.1'
            self.assertEqual(release.select_build_powershell(installations), installations/'7/pwsh.exe')

    def test_build_probes_share_one_deadline(self):
        installations = self.root/'PowerShell'
        for folder in ('7', '7.7', '8'):
            path = installations/folder/'pwsh.exe'
            path.parent.mkdir(parents=True)
            path.touch()
        with patch.object(release.time, 'monotonic', side_effect=[100, 100, 129, 131]), \
                patch.object(release.subprocess, 'run', side_effect=subprocess.TimeoutExpired('pwsh', 1)) as probe:
            with self.assertRaisesRegex(release.ReleaseError, '7.7'):
                release.select_build_powershell(installations)
            self.assertEqual([call.kwargs['timeout'] for call in probe.call_args_list], [10, 1])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.clean)
        self.root = Path(self.tmp.name)

    def clean(self):
        assert self.root.resolve().is_relative_to(Path(__file__).resolve().parent)
        self.tmp.cleanup()

    def git(self, repo, *args):
        return subprocess.check_output(['git','-C',str(repo),*args], text=True).strip()

    def test_ref_is_pinned_and_untracked_files_are_excluded(self):
        repo=self.root/'repo'; repo.mkdir()
        self.git(repo,'init','-q'); self.git(repo,'config','user.name','Fixture'); self.git(repo,'config','user.email','fixture@example.invalid')
        (repo/'source.txt').write_text('first\nsecond line\n')
        self.git(repo,'add','.'); self.git(repo,'commit','-qm','first')
        sha=release.resolve_commit(repo,'HEAD')
        (repo/'source.txt').write_text('second'); self.git(repo,'commit','-qam','second')
        (repo/'LOA-Connection.json').write_text('customer sentinel')
        dest=self.root/'clone'; release.clone_source(repo,sha,dest)
        self.assertEqual((dest/'source.txt').read_bytes(),b'first\r\nsecond line\r\n')
        self.assertFalse((dest/'LOA-Connection.json').exists())
        self.assertEqual(self.git(dest,'rev-parse','HEAD'),sha)
        with self.assertRaises(release.ReleaseError): release.resolve_commit(repo,'--help')

    def test_runtime_patch_isolated_from_enclosing_git_repository(self):
        import release_support as support
        repo=self.root/'enclosing';repo.mkdir();self.git(repo,'init','-q')
        (repo/'sample.txt').write_text('parent stays unchanged\n')
        snapshot=repo/'build/runtime-source';snapshot.mkdir(parents=True)
        (snapshot/'sample.txt').write_text('before\n')
        patch=repo/'change.patch';patch.write_text('diff --git a/sample.txt b/sample.txt\n--- a/sample.txt\n+++ b/sample.txt\n@@ -1 +1 @@\n-before\n+after\n')
        support.apply_runtime_patch(snapshot,patch)
        self.assertEqual((snapshot/'sample.txt').read_text(),'after\n')
        self.assertEqual((repo/'sample.txt').read_text(),'parent stays unchanged\n')
        with self.assertRaises(release.ReleaseError):support.apply_runtime_patch(snapshot,patch)

    def test_version_validation(self):
        self.assertEqual(release.validate_version('0.9.233'),'0.9.233')
        for invalid in ['','v1.2.3','1.2','1.2.3;whoami','1.2.999999','../x']:
            with self.subTest(invalid=invalid), self.assertRaises(release.ReleaseError): release.validate_version(invalid)

    def test_output_cannot_overlap_source_or_installed_distribution(self):
        source=self.root/'source'; source.mkdir()
        installed=self.root/'installed'; installed.mkdir()
        for output in [source,source/'releases',self.root,installed/'releases']:
            with self.assertRaises(release.ReleaseError): release.validate_release_root(output,source,[installed])
        release.validate_release_root(self.root/'releases',source,[installed])

    def test_existing_runs_or_published_junction_rejected_before_writes(self):
        source=self.root/'source';source.mkdir()
        releases=self.root/'releases';releases.mkdir()
        target=self.root/'protected';target.mkdir()
        for name in ['runs','published']:
            link=releases/name
            subprocess.run(['cmd','/c','mklink','/J',str(link),str(target)],check=True,capture_output=True)
            try:
                with self.subTest(name=name),self.assertRaises(release.ReleaseError):
                    release.validate_release_root(releases,source,[target])
                self.assertEqual(list(target.iterdir()),[])
            finally: link.rmdir()

    def test_missing_junction_detection_fails_closed(self):
        with patch.object(release.Path,'is_junction',None), self.assertRaises(release.ReleaseError):
            release.reject_links(self.root)

    def test_publication_junction_rejected_before_rename(self):
        candidate,_=self.package()
        target=self.root/'protected';target.mkdir();link=self.root/'published'
        subprocess.run(['cmd','/c','mklink','/J',str(link),str(target)],check=True,capture_output=True)
        try:
            with self.assertRaises(release.ReleaseError): release.publish_package(candidate,link/'release')
            self.assertTrue(candidate.exists())
            self.assertEqual(list(target.iterdir()),[])
        finally: link.rmdir()

    def package(self,name='candidate'):
        candidate=self.root/name; package=candidate/'M365-LOA-Secure'; package.mkdir(parents=True)
        for name in release.PUBLIC_FILES-{'SHA256SUMS.txt'}:
            p=package/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text('fixture '+name)
        release.write_checksums(package)
        return candidate,package

    def test_clean_zip_hashes_and_existing_release_preserved(self):
        candidate,package=self.package()
        dest=self.root/'published'; release.publish_package(candidate,dest)
        with zipfile.ZipFile(dest/'M365-LOA-Secure.zip') as z:
            self.assertEqual(set(z.namelist()),{'M365-LOA-Secure/'+n for n in release.PUBLIC_FILES})
        candidate2=self.root/'second'; candidate2.mkdir()
        with self.assertRaises(release.ReleaseError): release.publish_package(candidate2,dest)
        self.assertTrue((dest/'M365-LOA-Secure.zip').exists())

    def test_extra_customer_file_blocks_publication(self):
        candidate,package=self.package()
        (package/'customer.pfx').write_text('private sentinel')
        with self.assertRaises(release.ReleaseError): release.publish_package(candidate,self.root/'published')
        self.assertFalse((self.root/'published').exists())

    def test_changed_file_blocks_publication(self):
        candidate,package=self.package(); (package/'README.md').write_text('changed after hash')
        with self.assertRaises(release.ReleaseError): release.publish_package(candidate,self.root/'published')

    def test_concurrent_candidates_remain_separate(self):
        first,_=self.package('run-a'); second,_=self.package('run-b')
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(release.publish_package,candidate,self.root/name) for candidate,name in [(first,'published-a'),(second,'published-b')]]
            archives=[future.result() for future in futures]
        self.assertEqual(len(set(archives)),2)
        for archive in archives:
            release.verify_package(archive.parent/'M365-LOA-Secure')
            self.assertEqual(release.read_json(archive.parent/'COMPLETE.json')['zip_sha256'],release.sha(archive))

    def test_failed_step_returns_failure_and_evidence(self):
        import sys
        logs=self.root/'logs';logs.mkdir()
        with self.assertRaisesRegex(release.ReleaseError,'exit 17'):
            release.run_step('deliberate-failure',[sys.executable,'-c','raise SystemExit(17)'],self.root,logs)
        self.assertEqual(release.read_json(logs/'deliberate-failure.json')['exit_code'],17)

    def test_suite_failure_or_missing_containers_rejected(self):
        from release_support import validate_suite
        path=self.root/'suite.json'
        good={'Verdict':'PASS','Failed':0,'NotRun':0,'Inconclusive':0,'Total':4,'Passed':4,'Skipped':0,'Containers':2,'Files':2,'Failures':[], 'Shards':1,'ShardResults':[{'ExitCode':0,'TimedOut':False,'HasResult':True}]}
        path.write_text(json.dumps(good)); validate_suite(path,2)
        for field,value in [('Verdict','FAIL'),('NotRun',1),('Containers',1),('Total',0),('Failed',1)]:
            doc=dict(good); doc[field]=value; path.write_text(json.dumps(doc))
            with self.subTest(field=field),self.assertRaises(release.ReleaseError): validate_suite(path,2)

    def test_suite_missing_shard_receipts_rejected(self):
        from release_support import validate_suite
        path=self.root/'suite.json'
        path.write_text(json.dumps({'Verdict':'PASS','Failed':0,'NotRun':0,'Inconclusive':0,'Total':4,'Passed':4,'Skipped':0,'Containers':2,'Files':2,'Failures':[]}))
        with self.assertRaises(release.ReleaseError): validate_suite(path,2)

    def test_only_reviewed_optional_skips_are_accepted(self):
        from release_support import validate_suite
        path=self.root/'suite.json'
        path.write_text(json.dumps({'Verdict':'PASS','Failed':0,'NotRun':0,'Inconclusive':0,'Total':2,'Passed':1,'Skipped':1,'Containers':1,'Files':1,'Failures':[], 'Shards':1,'ShardResults':[{'ExitCode':0,'TimedOut':False,'HasResult':True}]}))
        xml=self.root/'shard-1.xml'
        for name in ['Complete-LoaWordDocument -- the Word refresh (LOA_TEST_WORD=1 only).fills the Table of Contents, clears the update-fields flag and the dirty marker, and stamps Word as the application', 'Invoke-LoaScriptAnalysis contract.rejects an explicit symbolic-link file when the host grants link privilege']:
            xml.write_text('<test-results><test-case result="Skipped" name="'+name+'" /></test-results>')
            validate_suite(path,1)
        demo='Reviewed account in the emitted heatmap.omits reviewed free text from the static demo utility output'
        xml.write_text(f'<test-results><test-case result="Ignored" executed="False" name="{demo}" /></test-results>')
        source=self.root/'source'
        source.mkdir()
        validate_suite(path,1,source)
        (source/'anonymize_heatmap.py').touch()
        with self.assertRaises(release.ReleaseError): validate_suite(path,1,source)
        xml.write_text('<test-results><test-case result="Skipped" name="Required audit collection produces docx evidence" /></test-results>')
        with self.assertRaises(release.ReleaseError): validate_suite(path,1)

    def runtime(self):
        from release_support import FIXED
        source=self.root/'source'; source.mkdir()
        for name in FIXED | {'scenarios/010-Test.ps1','modules/Test.psm1'}:
            p=source/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('fixture')
        return source

    def test_added_scenario_included_and_unknown_data_rejected(self):
        from release_support import runtime_files
        source=self.runtime(); (source/'scenarios/020-New.ps1').write_text('new')
        self.assertIn('scenarios/020-New.ps1',runtime_files(source))
        (source/'data/NewDependency.json').write_text('{}')
        with self.assertRaises(release.ReleaseError): runtime_files(source)

    def test_reviewed_standalone_probes_do_not_block_or_enter_runtime(self):
        from release_support import runtime_files
        source=self.runtime()
        probes={'tools/Invoke-GovernanceProbe.ps1','tools/Invoke-MamPolicyProbe.ps1'}
        for name in probes:(source/name).write_text('standalone developer probe')
        files=runtime_files(source)
        self.assertIn('Invoke-M365LOA.ps1',files)
        self.assertTrue(probes.isdisjoint(files),'Standalone probes were shipped in the audit runtime')
        (source/'tools/UnreviewedProbe.ps1').write_text('unreviewed dependency')
        with self.assertRaisesRegex(release.ReleaseError,'UnreviewedProbe'):
            runtime_files(source)

    def test_new_helper_dependency_outside_runtime_directories_rejected(self):
        from release_support import runtime_files
        source=self.runtime()
        (source/'tools/NewHelper.ps1').write_text('function Get-NewData {42}')
        (source/'modules/Test.psm1').write_text(". (Join-Path $PSScriptRoot '../tools/NewHelper.ps1')")
        with self.assertRaisesRegex(release.ReleaseError,'layout'):
            runtime_files(source)

    def test_changed_overlay_anchor_blocks_preparation(self):
        source=self.root/'source';source.mkdir(); (source/'module.ps1').write_text('changed upstream\n')
        patch=self.root/'overlay.patch';patch.write_text('--- a/module.ps1\n+++ b/module.ps1\n@@ -1 +1 @@\n-original\n+secure\n')
        with self.assertRaises(release.ReleaseError): release.git(source,'apply','--check',str(patch))
        self.assertEqual((source/'module.ps1').read_text(),'changed upstream\n')

if __name__=='__main__': unittest.main()
