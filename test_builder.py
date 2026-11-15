"""Behavioral tests for the maintainer controller; no production mutations."""
import importlib.util, json, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

class BuilderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path=Path(__file__).parent/'builder/core.py'

    def core(self):
        self.assertTrue(self.path.exists(), 'Build Manager controller is not implemented')
        spec=importlib.util.spec_from_file_location('builder_core',self.path)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        return module

    def test_release_point_is_not_later_unreleased_commit(self):
        c=self.core()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            def git(*args): return subprocess.check_output(['git','-C',tmp,*args],text=True).strip()
            git('init','-q','-b','main');git('config','user.email','fixture@example.invalid');git('config','user.name','Fixture')
            for version,subject in [('1.0.0','Release v1.0.0'),('1.0.1','Release v1.0.1'),('1.0.1','Unreleased changes')]:
                (p/'CHANGELOG.md').write_text(f'Current: **v{version}**\n{subject}\n')
                git('add','.');git('commit','-qm',subject)
                if subject=='Release v1.0.1': expected=git('rev-parse','HEAD')
            rows=c.release_points(p,'main')
            self.assertEqual([r['version'] for r in rows],['1.0.1','1.0.0'])
            self.assertEqual(rows[0]['commit'],expected)

    def test_discovery_keeps_source_test_evidence_separate_from_secure_compatibility(self):
        import sys, types
        c=self.core();sha='a'*40
        api=types.ModuleType('source_compatibility')
        api.check_revision=lambda source,commit,tool: {'compatible':False,'reason':'Unsupported runtime contract','contract':'','source_commit':commit}
        def git(source,*args):
            return 'https://github.com/b5rman/M365-LOA-v2.git' if args[0]=='remote' else 'refs/remotes/origin/master'
        row={'version':'0.9.235','commit':sha,'date':'2026-11-15','evidence':'Not verified'}
        runs=[dict(headSha=sha,event='push',headBranch='master',workflowName=name,status='completed',conclusion='success',createdAt='2026-11-15',executed=True) for name in ['Pester Tests','PowerShell Static Analysis']]
        with patch.dict(sys.modules,{'source_compatibility':api}),patch.object(c,'git',side_effect=git),patch.object(c,'release_points',return_value=[row]),patch.object(c,'run_json',return_value=runs),patch.object(c,'attach_execution_evidence'):
            result=c.discover_versions(Path('.'))['versions'][0]
        self.assertEqual(result['evidence'],'GitHub checks passed')
        self.assertFalse(result['compatibility']['compatible'])
        self.assertIn('Secure incompatible',result['display'])
        self.assertEqual(result['compatibility']['reason'],'Unsupported runtime contract')

    def test_incompatible_package_is_rejected_before_key_list_or_build(self):
        import sys, types
        c=self.core();sha='a'*40;calls=[]
        api=types.ModuleType('source_compatibility')
        def inspect(source,commit,tool):
            calls.append(commit)
            return {'compatible':False,'reason':'This source needs a different runtime contract','contract':'','source_commit':commit}
        api.check_revision=inspect
        with patch.dict(sys.modules,{'source_compatibility':api}),patch.object(c,'version_at',return_value='0.9.235'),patch.object(c,'run_json',side_effect=AssertionError('Key service must not be contacted')),patch.object(c,'run_build',side_effect=AssertionError('Build must not start')):
            try:c.create_package(Path('.'),Path('.'),{'company':'Fixture','commit':sha,'version':'0.9.235','newKey':True},lambda row:None)
            except c.ReleaseBuildError as error:result=c.failure_result('package',error)
            else:self.fail('Unsupported source was accepted')
        self.assertEqual(calls,[sha])
        self.assertIn('different runtime contract',result['error'])
        self.assertFalse(result['refreshKeys'])

    def test_package_rejects_unchecked_or_wrong_revision_compatibility(self):
        import sys, types
        c=self.core();sha='a'*40
        api=types.ModuleType('source_compatibility')
        candidates=[{'compatible':'true','source_commit':sha},
                    {'compatible':True,'source_commit':'b'*40},
                    ValueError('Source inspection unavailable')]
        for candidate in candidates:
            with self.subTest(candidate=candidate):
                def inspect(source,commit,tool):
                    if isinstance(candidate,Exception):raise candidate
                    return candidate
                api.check_revision=inspect
                with patch.dict(sys.modules,{'source_compatibility':api}),patch.object(c,'version_at',return_value='0.9.235'),patch.object(c,'run_json',side_effect=AssertionError('Unchecked source contacted key service')):
                    try:c.create_package(Path('.'),Path('.'),{'company':'Fixture','commit':sha,'version':'0.9.235','newKey':True},lambda row:None)
                    except c.ReleaseBuildError as error:result=c.failure_result('package',error)
                    else:self.fail('Unchecked compatibility accepted')
                self.assertFalse(result['refreshKeys'])

    def test_evidence_requires_exact_push_and_both_latest_successes(self):
        c=self.core();sha='a'*40
        runs=[dict(headSha=sha,event='push',headBranch='main',workflowName=n,status='completed',conclusion='success',createdAt='2026-01-01',executed=True,url='https://github.com/example') for n in ['Pester Tests','PowerShell Static Analysis']]
        self.assertEqual(c.evidence_status(runs,sha,'main'),'GitHub checks passed')
        self.assertEqual(c.evidence_status(runs,'b'*40,'main'),'Not verified')
        self.assertEqual(c.evidence_status([{**r,'event':'pull_request'} for r in runs],sha,'main'),'Not verified')
        self.assertEqual(c.evidence_status(runs+[dict(runs[0],conclusion='failure',createdAt='2026-01-02')],sha,'main'),'Checks failed')
        self.assertEqual(c.evidence_status(runs+[dict(runs[0],status='in_progress',createdAt='2026-01-02')],sha,'main'),'Checks running')
        self.assertEqual(c.evidence_status(runs[:1],sha,'main'),'Not verified')
        self.assertEqual(c.evidence_status([{**r,'executed':False} for r in runs],sha,'main'),'Checks passed; test execution unverified')

    def test_arguments_preserve_company_as_data_and_never_interpolate_shell(self):
        c=self.core();name='A & B $(whoami) "test"'
        cmd=c.command_for(Path('C:/build space'),'Issue',{'company':name})
        self.assertIn(name,cmd);self.assertNotIn('-Command',cmd)
        self.assertIn('-File',cmd)
        self.assertEqual(cmd[-2:],['-Name',name])

    def test_expiry_requires_explicit_utc_and_delete_valid_id(self):
        c=self.core();key='12345678-1234-1234-1234-123456789abc'
        for value in ['2027-12-01','2027-12-01T00:00:00','garbage']:
            with self.assertRaises(ValueError):c.command_for(Path('.'),'SetExpiry',{'id':key,'expiry':value})
        self.assertEqual(c.command_for(Path('.'),'SetExpiry',{'id':key,'noExpiry':True})[-1],'-NoExpiry')
        with self.assertRaises(ValueError):c.command_for(Path('.'),'Delete',{'id':'bad'})
        self.assertEqual(c.command_for(Path('.'),'Delete',{'id':key})[-1],'-ConfirmDelete')

    def test_redaction_and_allowlist_do_not_expose_secrets(self):
        c=self.core();secret='loa_'+'a'*64;token='ghp_'+'x'*40
        self.assertNotIn(secret,c.redact(secret+' '+token));self.assertNotIn(token,c.redact(token))
        rows=c.key_rows([{'id':'12345678-1234-1234-1234-123456789abc','label':'Company','status':'active','expires_at':None,'key':secret,'keyFile':'secret.path'}])
        self.assertNotIn(secret,json.dumps(rows));self.assertNotIn('keyFile',rows[0]);self.assertEqual(rows[0]['expiry'],'No expiry')

    def test_company_receipt_is_bound_to_selected_archive_and_real_zip(self):
        c=self.core()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);out=root/'licence-service/private/company-packages/run';out.mkdir(parents=True)
            archive=out/'company.zip';archive.write_bytes(b'fixture')
            base=root/'base.zip';base.write_bytes(b'base')
            row={'zip':str(archive),'zipSha256':c.digest(archive),'sourceZip':str(base),'sourceZipSha256':c.digest(base),'nativeLicenceCheck':'passed','files':7,'licenceId':'12345678-1234-1234-1234-123456789abc','company':'A'}
            self.assertEqual(c.validate_package_result(root,row,base,'A',row['licenceId'])['zip'],str(archive))
            with self.assertRaises(ValueError):c.validate_package_result(root,row,base,'Other',row['licenceId'])
            archive.write_bytes(b'changed')
            with self.assertRaises(ValueError):c.validate_package_result(root,row,base,'A',row['licenceId'])

    def test_database_epoch_expiry_is_rendered_and_expired(self):
        c=self.core();key='12345678-1234-1234-1234-123456789abc'
        rows=c.key_rows([{'id':key,'label':'A','status':'active','expires_at':1}])
        self.assertTrue(rows[0]['expired']);self.assertEqual(rows[0]['expiry'],'1970-01-01T00:00:01Z')

    def test_reuse_requires_same_source_and_all_build_inputs(self):
        c=self.core()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'releases/published/run/M365-LOA-Secure.zip';p.parent.mkdir(parents=True);p.touch()
            class Reader:
                def read_base(self,path):return {},{'source_commit':'a'*40,'version':'1.0.0','tool_sha256':'old'},''
            with patch.object(c,'load_package_module',return_value=Reader()),patch.object(c,'current_tool_hash',return_value='new'):
                self.assertIsNone(c.reusable_release(Path(tmp),'a'*40,'1.0.0'))
            with patch.object(c,'load_package_module',return_value=Reader()),patch.object(c,'current_tool_hash',return_value='old'):
                self.assertEqual(c.reusable_release(Path(tmp),'a'*40,'1.0.0'),p)
                self.assertIsNone(c.reusable_release(Path(tmp),'b'*40,'1.0.0'))

    def test_verified_source_receipt_is_not_accepted_for_another_revision(self):
        c=self.core()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);archive=root/'releases/published/run/M365-LOA-Secure.zip';archive.parent.mkdir(parents=True);archive.touch()
            metadata={'source_commit':'a'*40,'version':'1.0.0','built_utc':'2026-01-01','verification':{'source_tests':{'Passed':10,'Failed':0,'Skipped':0,'Total':10}}}
            class Reader:
                def read_base(self,path):return {},metadata,''
            rows=[{'commit':'b'*40,'version':'1.0.0','date':'2026-01-02','evidence':'Not verified'}]
            with patch.object(c,'load_package_module',return_value=Reader()),patch.object(c,'version_at',return_value='1.0.0'),patch.object(c,'git',return_value=''):
                result=c.add_verified_sources(rows,root,root,'main')
                self.assertEqual(result[0]['evidence'],'Not verified')
                self.assertEqual(result[1]['commit'],'a'*40)
                self.assertEqual(result[1]['evidence'],'Source tests passed')
            metadata['verification']['source_tests']['Failed']=1
            with patch.object(c,'load_package_module',return_value=Reader()):
                self.assertEqual(len(c.add_verified_sources(rows,root,root,'main')),1)

    def test_package_workflow_passes_exact_archive_and_existing_key(self):
        c=self.core();identifier='12345678-1234-1234-1234-123456789abc'
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);private=root/'licence-service/private';private.mkdir(parents=True)
            (private/(identifier+'.key')).write_text('synthetic test fixture')
            base=root/'chosen version.zip';base.write_bytes(b'base')
            output=private/'company-packages/run/out.zip';output.parent.mkdir(parents=True);output.write_bytes(b'zip')
            calls=[]
            def provider(argv,cwd,**kwargs):
                calls.append(argv)
                if '-Action' in argv:return [{'id':identifier,'label':'A & B','status':'active','expires_at':None}]
                return {'zip':str(output),'zipSha256':c.digest(output),'sourceZip':str(base),'sourceZipSha256':c.digest(base),'nativeLicenceCheck':'passed','files':7,'company':'A & B','licenceId':identifier}
            class Reader:
                def read_base(self,path):return {},{'source_commit':'a'*40,'version':'1.0.0'},''
            with patch.object(c,'revision_compatibility',return_value={'compatible':True}),patch.object(c,'version_at',return_value='1.0.0'),patch.object(c,'run_json',side_effect=provider),patch.object(c,'reusable_release',return_value=base),patch.object(c,'load_package_module',return_value=Reader()):
                result=c.create_package(root,root,{'company':'A & B','commit':'a'*40,'version':'1.0.0','id':identifier},lambda row:None)
            self.assertEqual(result['zip'],str(output));self.assertEqual(len(calls),2)
            self.assertEqual(calls[-1][-4:],['-ReleaseZip',str(base),'-LicenceId',identifier])

    def test_job_execution_requires_real_test_and_analysis_steps(self):
        c=self.core()
        payload={'jobs':[{'conclusion':'success','steps':[{'name':'Run Pester Tests','status':'completed','conclusion':'skipped'}]}]}
        self.assertFalse(c.executed_tests(payload,'Pester Tests'))
        payload['jobs'][0]['steps'][0]['conclusion']='success'
        self.assertTrue(c.executed_tests(payload,'Pester Tests'))
        self.assertFalse(c.executed_tests(payload,'PowerShell Static Analysis'))

    def test_timeout_does_not_leave_owned_child_running(self):
        import time, os
        c=self.core()
        with tempfile.TemporaryDirectory() as tmp:
            marker=Path(tmp)/'child-completed'
            child="import time;from pathlib import Path;time.sleep(1.5);Path("+repr(str(marker))+").touch()"
            parent="import subprocess,sys,time;subprocess.Popen([sys.executable,'-c',"+repr(child)+"]);time.sleep(10)"
            with self.assertRaises(subprocess.TimeoutExpired):c.run_text(['python','-c',parent],Path(tmp),timeout=.5)
            time.sleep(2)
            self.assertFalse(marker.exists(),'Timed-out wrapper left its child running')

    def test_failed_cli_operation_persists_safe_error_and_log_path(self):
        import sys
        self.core()
        with tempfile.TemporaryDirectory() as tmp:
            request={'workspace':tmp,'source':tmp,'action':'unknown'}
            run=subprocess.run([sys.executable,str(self.path.parent/'cli.py')],input=json.dumps(request),capture_output=True,text=True,encoding='utf-8')
            self.assertEqual(run.returncode,1)
            result=json.loads(run.stdout.splitlines()[-1])
            self.assertFalse(result['ok']);self.assertIn('log',result)
            saved=json.loads(Path(result['log']).read_text(encoding='utf-8').splitlines()[-1])
            self.assertEqual(saved['error'],result['error'])
            self.assertFalse(saved['ok'])

    def test_mutation_waits_for_backend_stage_timeouts_and_refreshes_once(self):
        c=self.core();calls=[]
        def provider(argv,cwd,**kwargs):
            calls.append((argv,kwargs));return []
        with patch.object(c,'run_json',side_effect=provider):
            c.execute(Path('.'),Path('.'),{'action':'Revoke','id':'12345678-1234-1234-1234-123456789abc'},lambda row:None)
        self.assertEqual(len(calls),2)
        self.assertEqual(calls[0][1],{'timeout':None})
        self.assertEqual(calls[1][0][calls[1][0].index('-Action')+1],'List')

    def test_login_console_output_never_enters_json_channel(self):
        import sys
        c=self.core()
        source="import sys;sys.path.insert(0,"+repr(str(self.path.parent))+ ");import core;core.run_console_command([sys.executable,'-c',\"print('console text only')\"],'.')"
        result=subprocess.run([sys.executable,'-c',source],capture_output=True,text=True,creationflags=subprocess.CREATE_NEW_CONSOLE,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout,'')

    def test_backend_nonzero_and_malformed_json_are_failures(self):
        c=self.core()
        with self.assertRaises(RuntimeError):c.run_json(['python','-c','raise SystemExit(3)'],Path('.'))
        with self.assertRaises(ValueError):c.run_json(['python','-c','print("not json")'],Path('.'))

    def test_build_failure_reports_matching_receipt_without_key_uncertainty(self):
        import sys
        c=self.core();commit='a'*40
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runs=root/'releases/runs';runs.mkdir(parents=True)
            # An actual child process writes a release failure, without invoking a build or service.
            receipt=runs/'failed-run/result.json'
            reason='Unsupported source dependency layout; review new files: M365-LOA-v08.ps1'
            child=("from pathlib import Path;import json;"
                   "p=Path("+repr(str(receipt))+");p.parent.mkdir();"
                   "p.write_text(json.dumps("+repr({'source_commit':commit,'status':'failed','error':reason})+"));"
                   "print('[prerequisites] passed');raise SystemExit(1)")
            popen=subprocess.Popen
            with patch.object(c.subprocess,'Popen',side_effect=lambda argv,**kwargs:popen([sys.executable,'-c',child],**kwargs)):
                try:c.run_build(root,root,commit,lambda row:None)
                except RuntimeError as error:result=c.failure_result('package',error)
                else:self.fail('Failed release was accepted')
            self.assertIn(reason+'\nSee build result:',result['error'])
            self.assertIn(str(receipt),result['error'])
            self.assertFalse(result['refreshKeys'],'Build-only failure incorrectly implies key mutation')

    def test_key_refresh_is_required_after_uncertain_mutation(self):
        c=self.core()
        result=c.failure_result('Revoke',RuntimeError('unknown'))
        self.assertTrue(result['refreshKeys']);self.assertFalse(result['ok'])
        self.assertFalse(c.failure_result('versions',RuntimeError())['refreshKeys'])
        self.assertTrue(c.failure_result('package',RuntimeError('unknown'))['refreshKeys'])

if __name__=='__main__':unittest.main()
