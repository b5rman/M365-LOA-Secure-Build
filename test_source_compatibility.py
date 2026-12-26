from pathlib import Path
import copy, json, subprocess, tempfile, unittest
import source_compatibility as contract

class ContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.doc={"schemaVersion":1,"memorySourceVersion":1,
            "entryPoints":{"audit":"Invoke-M365LOA.ps1","auditLogProbe":"tools/Invoke-AuditLogProbe.ps1"},
            "profiles":["Standard","Secure"],"classSource":"modules/Classes.psm1",
            "moduleDirectory":"modules","scenarioDirectory":"scenarios",
            "reportScripts":["postprocess/M365-Heatmap.ps1","postprocess/M365-SummaryXLS.ps1","postprocess/M365-RemediationPlan.ps1"],
            "dataFiles":["data/LOA_RulePack_M365.json","data/M365SkuData.json","data/M365SkuPricing.csv","remediation/RemediationActions.json"],
            "testModules":{"Pester":"5.7.1","Microsoft.Graph.Authentication":"2.36.1","Microsoft.Graph.Identity.DirectoryManagement":"2.36.1","ImportExcel":"7.8.10"}}
        self.doc.update(nodeTestDependencies={'docx':'9.6.1'},moduleFiles=['modules/Classes.psm1','modules/Helpers.psm1'],scenarioFiles=['scenarios/010-Test.ps1'],memoryTestFiles=['tests/Classes.Tests.ps1','tests/Scenarios.Tests.ps1','tests/ScenarioEngine.Tests.ps1'])
        self.names=set(self.doc['memoryTestFiles'])|set(self.doc['entryPoints'].values())|set(self.doc['reportScripts'])|set(self.doc['dataFiles'])|{'modules/Classes.psm1','modules/Helpers.psm1','scenarios/010-Test.ps1',contract.EXPORTER,contract.MANIFEST,'tools/Invoke-LoaSuite.ps1'}
        self.write_tree()

    def write_tree(self):
        for name in self.names:
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text('{}' if name.endswith('.json') else '# fixture',encoding='utf-8')
        (self.root/contract.MANIFEST).write_text(json.dumps(self.doc),encoding='utf-8')

    def git(self,*args):
        return subprocess.check_output(['git','-C',str(self.root),*args],text=True,encoding='utf-8').strip()

    def commit(self):
        self.git('init','-q');self.git('config','user.name','Fixture');self.git('config','user.email','fixture@example.invalid')
        self.git('add','.');self.git('commit','-qm','fixture')
        return self.git('rev-parse','HEAD')

    def test_unrelated_files_do_not_change_payload(self):
        first=contract.snapshot_contract(self.root)
        (self.root/'tools/New-DeveloperTool.ps1').write_text('throw "not shipped"',encoding='utf-8')
        (self.root/'Customer.key').write_text('private sentinel',encoding='utf-8')
        second=contract.snapshot_contract(self.root)
        self.assertEqual(first['files'],second['files'])
        self.assertNotIn(contract.EXPORTER,first['files'])
        self.assertNotIn(contract.MANIFEST,first['files'])
        self.assertEqual(first['scenario_count'],1)

    def test_missing_runtime_input_and_undeclared_runtime_type_rejected(self):
        (self.root/'modules/Classes.psm1').unlink()
        with self.assertRaisesRegex(ValueError,'Classes'):contract.snapshot_contract(self.root)
        self.write_tree()
        (self.root/'modules/helper.ps1').write_text('# dependency',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'runtime'):contract.snapshot_contract(self.root)

    def test_missing_declared_module_and_scenario_fail_preflight(self):
        for name in ['modules/Helpers.psm1','scenarios/010-Test.ps1']:
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,'Missing'):
                contract.validate_manifest(self.doc,self.names-{name})
        with self.assertRaisesRegex(ValueError,'Undeclared'):
            contract.validate_manifest(self.doc,self.names|{'modules/New.psm1'})

    def test_windows_directory_aliases_fail_before_checkout(self):
        for name in ['MODULES/Classes.psm1','POSTPROCESS/M365-Heatmap.ps1','PACKAGING/loa-runtime-contract.json']:
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,'collision'):
                contract.validate_manifest(self.doc,self.names|{name})

    def test_schema_paths_and_data_are_strict(self):
        changes=[('schemaVersion',2),('schemaVersion',True),('memorySourceVersion',2),('classSource','../Classes.psm1'),('moduleDirectory','modules/..'),('dataFiles',self.doc['dataFiles']+['modules/Helpers.psm1']),('testModules',{'Pester':'5.7.1; bad'})]
        for key,value in changes:
            with self.subTest(key=key,value=value):
                row=copy.deepcopy(self.doc);row[key]=value
                with self.assertRaises(ValueError):contract.validate_manifest(row,self.names)

    def test_duplicate_json_keys_and_case_collisions_rejected(self):
        (self.root/contract.MANIFEST).write_text('{"schemaVersion":1,"schemaVersion":2}',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'Duplicate'):contract.snapshot_contract(self.root)
        with self.assertRaisesRegex(ValueError,'collision'):contract.validate_manifest(self.doc,self.names|{'modules/classes.psm1'})

    def test_revision_is_exact_ignores_dirty_tree_and_checks_required_files(self):
        revision=self.commit()
        (self.root/'modules/Classes.psm1').unlink()
        result=contract.check_revision(self.root,revision,Path(__file__).parent)
        self.assertIs(result['compatible'],True)
        self.assertEqual(result['source_commit'],revision)
        self.assertEqual(result['contract'],'loa-runtime-v1')
        self.git('add','-u');self.git('commit','-qm','remove class')
        bad=contract.check_revision(self.root,self.git('rev-parse','HEAD'),Path(__file__).parent)
        self.assertIs(bad['compatible'],False)
        self.assertIn('Classes',bad['reason'])
        with self.assertRaises(ValueError):contract.check_revision(self.root,'HEAD',Path(__file__).parent)

    def test_git_replace_cannot_change_selected_commit_compatibility(self):
        valid=self.commit()
        (self.root/contract.MANIFEST).unlink()
        self.git('add','-u');self.git('commit','-qm','without contract')
        invalid=self.git('rev-parse','HEAD')
        for selected,replacement,expected in [(invalid,valid,False),(valid,invalid,True)]:
            with self.subTest(selected=selected,expected=expected):
                self.git('replace',selected,replacement)
                try:
                    result=contract.check_revision(self.root,selected,Path(__file__).parent)
                    self.assertIs(result['compatible'],expected)
                    self.assertEqual(result['source_commit'],selected)
                finally:self.git('replace','-d',selected)

    def test_tree_object_cannot_be_used_as_a_tested_commit(self):
        self.commit()
        tree=self.git('rev-parse','HEAD^{tree}')
        result=contract.check_revision(self.root,tree,Path(__file__).parent)
        self.assertIs(result['compatible'],False)
        self.assertIn('commit',result['reason'])

    def test_unknown_legacy_revision_is_not_silently_patched(self):
        (self.root/contract.MANIFEST).unlink()
        result=contract.check_revision(self.root,self.commit(),Path(__file__).parent)
        self.assertIs(result['compatible'],False)
        self.assertIn('contract',result['reason'])

    def test_consumer_selects_declared_inputs_and_source_test_pins(self):
        import release_support as support
        names=support.runtime_files(self.root)
        self.assertEqual(names,set(contract.snapshot_contract(self.root)['files']))
        output=self.root/'test-run';output.mkdir()
        command=support.source_suite_command(self.root,output/'tests',output/'build')
        self.assertIn("-RequiredVersion '5.7.1'",(output/'prerequisites.ps1').read_text())
        self.assertNotIn('.github/workflows',str(command))

    def test_source_worker_decodes_node_utf8_and_preserves_failure(self):
        import release_support as support
        output=self.root/'test run'
        output.mkdir()
        (self.root/'tools/Invoke-LoaSuite.ps1').write_text("""
param($Shards,$PesterVersion,$PinnedModule,$OutputDirectory,$WorkerPath)
if (!$WorkerPath) { throw 'Worker not configured' }
[Console]::OutputEncoding=[Text.Encoding]::GetEncoding(850)
& $WorkerPath -JobPath $OutputDirectory
exit $LASTEXITCODE
""",encoding='utf-8')
        (self.root/'tools/LoaSuite.Worker.ps1').write_text("""
param($JobPath)
$value = & node -e 'console.log(String.fromCodePoint(8364,8230))'
if ($value -cne '€…') { throw 'Broken Node output' }
[IO.File]::WriteAllText($JobPath, $value)
exit 19
""",encoding='utf-8')
        result_path=output/'job output'
        command=support.source_suite_command(self.root,result_path,output/'build')
        run=subprocess.run(command['suite'],cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(run.returncode,19,run.stderr)
        self.assertEqual(result_path.read_text(encoding='utf-8'),'€…')

    def test_shared_scenario_fixtures_stay_in_reference_tests(self):
        import shutil, sys
        from release_support import replace
        tool=Path(__file__).parent
        build=self.root/'build'
        (build/'runtime-source/tools').mkdir(parents=True)
        (build/'source-runtime-contract.json').write_text('{"memoryTestFiles":[]}')
        (build/'runtime_export.py').write_text('def export_runtime(*args): pass')
        shutil.copyfile(tool/'source_compatibility.py',build/'source_compatibility.py')
        shutil.copyfile(tool/'verify-reports.ps1',build/'verify-reports.ps1')
        script=build/'prepare-verification.py'
        shutil.copyfile(tool/script.name,script)
        replace(script,r"Path(r'D:\M365-LOA-v2\tests')","(ROOT.parent/'tests')",2)
        replace(script,r"Path(r'D:\M365-LOA-v2\tools\Measure-AssessmentText.ps1')","(ROOT.parent/'tools/Measure-AssessmentText.ps1')")
        (self.root/'tools/Measure-AssessmentText.ps1').touch()
        for name in ('OverlapRemovalFixtures.ps1','Helpers.psm1','Other.Tests.ps1','private.key'):
            (self.root/'tests'/name).write_text('fixture')
        subprocess.run([sys.executable,str(script)],check=True,capture_output=True,timeout=30)
        self.assertEqual({p.name for p in (build/'test-reference/tests').iterdir()},
                         {'OverlapRemovalFixtures.ps1','Helpers.psm1'})
        self.assertFalse(any((build/'scenario-tests').iterdir()))
        self.assertFalse((build/'runtime-source/tests').exists())

    def test_node_dependencies_are_installed_in_the_isolated_checkout_without_scripts(self):
        import release_support as support
        output=self.root/'node-run';output.mkdir()
        command=support.source_suite_command(self.root,output/'tests',output/'build')
        self.assertEqual(command['node_dependencies'],{'docx':'9.6.1'})
        script=Path(command['node_setup'][3]).read_text(encoding='utf-8')
        self.assertIn('--ignore-scripts',script)
        self.assertIn('--prefix $Source',script)
        self.assertIn('9.6.1',command['node_setup'])
        for bad in ['latest','9.6.1; whoami',True]:
            doc=copy.deepcopy(self.doc);doc['nodeTestDependencies']['docx']=bad
            with self.subTest(bad=bad),self.assertRaises(ValueError):contract.validate_manifest(doc,self.names)

    def test_real_bootstrap_selects_secure_profile_only_for_audit(self):
        import io, struct, zipfile
        tooling=Path(__file__).resolve().parent
        for entry,profile in [('Invoke-M365LOA.ps1','Secure'),('tools/Invoke-AuditLogProbe.ps1','Standard')]:
            with self.subTest(entry=entry):
                buffer=io.BytesIO()
                with zipfile.ZipFile(buffer,'w') as archive:
                    archive.writestr('memory-loader.ps1',(tooling/'memory-loader.ps1').read_bytes())
                    archive.writestr(entry,"param([string]$OutputProfile='Standard'); @{Profile=$OutputProfile}|ConvertTo-Json -Compress")
                header=json.dumps({'RuntimeRoot':str(self.root/'runtime'),'Entry':entry,'Arguments':['-OutputProfile','Standard']}).encode('utf-8')
                payload=buffer.getvalue()
                result=subprocess.run(['pwsh','-NoProfile','-File',str(tooling/'bootstrap.ps1')],input=struct.pack('<I',len(header))+header+struct.pack('<I',len(payload))+payload,capture_output=True,timeout=30)
                self.assertEqual(result.returncode,0,result.stderr.decode('utf-8','replace'))
                self.assertEqual(json.loads(result.stdout)['Profile'],profile)
                self.assertFalse((self.root/'runtime').exists())

    def test_export_receipt_hashes_and_membership_are_verified(self):
        import runtime_export
        from unittest.mock import patch
        dest=self.root/'export';source=self.root/'source';source.mkdir();expected={'modules/Classes.psm1'}
        def run(argv,**kwargs):
            from types import SimpleNamespace
            p=dest/'modules/Classes.psm1';p.parent.mkdir(parents=True);p.write_text('# result',encoding='utf-8')
            return SimpleNamespace(returncode=0,stdout=json.dumps({'schemaVersion':1,'mode':'Memory','files':{'modules/Classes.psm1':'0'*64},'scenarioCount':1}),stderr='')
        with patch.object(runtime_export.subprocess,'run',side_effect=run),self.assertRaisesRegex(ValueError,'hash'):
            runtime_export.export_runtime(source,dest,self.root/contract.EXPORTER,self.root/contract.MANIFEST,'Memory',expected)

    def test_symlink_git_mode_is_not_a_runtime_file(self):
        modes={n:'100644' for n in self.names};modes['modules/Helpers.psm1']='120000'
        with self.assertRaisesRegex(ValueError,'regular'):contract.validate_manifest(self.doc,self.names,modes)

if __name__=='__main__':unittest.main()
