from pathlib import Path
import copy, json, subprocess, tempfile, unittest
from unittest import mock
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

    def test_runtime_blob_limits_before_fetch(self):
        names = ['a.bin', 'b.bin', 'empty.bin']
        payloads = [b'a\x00\nb', b'a\x00\nb', b'']
        for name, payload in zip(names, payloads):
            (self.root/name).write_bytes(payload)
        commit = self.commit()
        # Count two paths to the same object twice. Neither failure may fetch payloads.
        for single, total, expected in [(3, 8, 'a.bin'), (4, 7, 'aggregate')]:
            with self.subTest(single=single, total=total), \
                    mock.patch.object(contract, 'MAX_BLOB_BYTES', single), \
                    mock.patch.object(contract, 'MAX_BATCH_BYTES', total), \
                    mock.patch.object(contract, 'git_bytes', wraps=contract.git_bytes) as git:
                with self.assertRaisesRegex(ValueError, expected):
                    list(contract.revision_blobs(self.root, commit, names))
                self.assertEqual(git.call_count, 1)
                self.assertTrue(git.call_args.args[2].startswith('--batch-check'))
        with mock.patch.object(contract, 'MAX_BLOB_BYTES', 4), \
                mock.patch.object(contract, 'MAX_BATCH_BYTES', 8):
            self.assertEqual(list(contract.revision_blobs(self.root, commit, names)),
                             list(zip(names, payloads)))

    def test_runtime_blob_invalid_metadata(self):
        oid = b'a'*40
        row = oid + b' blob 4\n'
        for reply in [b'', b'path missing\n', oid+b' tree 4\n', oid+b' blob -1\n', row*2]:
            with self.subTest(reply=reply), mock.patch.object(contract, 'git_bytes', return_value=reply) as git:
                with self.assertRaisesRegex(ValueError, 'metadata'):
                    list(contract.revision_blobs(self.root, 'b'*40, ['a.bin']))
                self.assertEqual(git.call_count, 1)

    def test_runtime_blob_wrong_reply(self):
        oid = b'a'*40
        metadata = oid+b' blob 4\n'
        for reply in [b'blob 5\n12345\n', b'blob 4\n123', b'blob 4\n1234\nextra']:
            with self.subTest(reply=reply), mock.patch.object(contract, 'git_bytes',
                    side_effect=[metadata, reply]) as git:
                with self.assertRaises(ValueError):
                    list(contract.revision_blobs(self.root, 'b'*40, ['a.bin']))
                self.assertEqual(git.call_args.kwargs['requests'], oid+b'\n')
                self.assertEqual(git.call_args.kwargs['max_bytes'], len(b'blob 4\n1234\n'))

    def test_requested_git_output_bound_includes_framing(self):
        reply = b'blob 4\n1234\n'
        result = subprocess.CompletedProcess([], 0, stdout=reply)
        with mock.patch.object(subprocess, 'run', return_value=result):
            for limit in (0, len(reply)-1):
                with self.subTest(limit=limit), self.assertRaisesRegex(ValueError, 'Git output'):
                    contract.git_bytes(self.root, 'cat-file', requests=b'oid\n', max_bytes=limit)
            self.assertEqual(contract.git_bytes(self.root, 'cat-file', requests=b'oid\n',
                                                max_bytes=len(reply)), reply)

    def test_v1_cannot_claim_review_support(self):
        self.doc['capabilities'] = {'consultantReview': {'version': 1, 'privateSchema': 1,
                                                        'module': 'modules/ConsultantReview.psm1'}}
        with self.assertRaisesRegex(ValueError, 'capabilit'):
            contract.validate_manifest(self.doc, self.names)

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
        for name in ('verify-reports.ps1','verify-memory-reports.ps1','report-fixture-entry.ps1'):
            verifier=(build/name).read_text(encoding='utf-8-sig')
            self.assertEqual(verifier.count("$AssessmentTextMode = "),1,name)
            self.assertIn("$AssessmentTextMode = 'Reviewed'",verifier,name)
            self.assertIn("Import-LoaMemoryModule 'modules/AssessmentText.psm1'",verifier,name)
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

    def test_receipt_stays_v1_and_checks_membership_and_count_independently(self):
        import hashlib, runtime_export
        from types import SimpleNamespace
        from unittest.mock import patch
        source = self.root/'source'
        source.mkdir()
        dest = self.root/'verified'
        dest.mkdir()
        name = 'modules/Classes.psm1'
        files = {name: hashlib.sha256(b'export').hexdigest()}

        def produce(*args, **kwargs):
            (dest/'modules').mkdir()
            (dest/name).write_bytes(b'export')
            return SimpleNamespace(returncode=0, stdout=json.dumps(receipt))

        valid = dict(schemaVersion=1, mode='Memory', files=files, scenarioCount=0)
        for override, reason in [({'schemaVersion': 2}, 'receipt'), ({'schemaVersion': True}, 'receipt'),
                                 ({'files': {}}, 'membership'), ({'scenarioCount': 1}, 'count')]:
            receipt = dict(valid, **override)
            with self.subTest(override=override), patch.object(runtime_export.subprocess, 'run', side_effect=produce):
                with self.assertRaisesRegex(ValueError, reason):
                    runtime_export.export_runtime(source, dest, self.root/contract.EXPORTER,
                                                  self.root/contract.MANIFEST, 'Memory', {name})
                (dest/name).unlink()
                (dest/'modules').rmdir()

    def test_symlink_git_mode_is_not_a_runtime_file(self):
        modes={n:'100644' for n in self.names};modes['modules/Helpers.psm1']='120000'
        with self.assertRaisesRegex(ValueError,'regular'):contract.validate_manifest(self.doc,self.names,modes)


class ConsultantReviewContractTests(unittest.TestCase):
    def test_coordinated_review_contract(self):
        import hashlib
        text = '''{
  "schemaVersion": 2,
  "memorySourceVersion": 1,
  "receipt": 1,
  "capabilities": {
    "consultantReview": {
      "version": 1,
      "privateSchema": 1,
      "module": "modules/ConsultantReview.psm1"
    }
  },
  "entryPoints": {
    "audit": "Invoke-M365LOA.ps1",
    "auditLogProbe": "tools/Invoke-AuditLogProbe.ps1"
  },
  "exports": {
    "modules/ConsultantReview.psm1": {
      "Invoke-LoaConsultantReview": [
        "Operation",
        "ConsultantReviewFolder",
        "Destination"
      ]
    },
    "modules/ReportReproduce.psm1": {
      "Read-LoaReproduceArchive": [
        "SourceFolder",
        "RunStamp"
      ],
      "New-LoaReproduceStage": [
        "Archive",
        "Projection",
        "Stage"
      ]
    },
    "modules/SecureReports.psm1": {
      "Invoke-LoaSecureReviewRender": [
        "Stage",
        "Snapshot",
        "RunStamp"
      ]
    }
  },
  "operations": [
    "Validate",
    "Apply"
  ],
  "working": [
    "LicenseOptimization.csv",
    "SkuInventory.csv",
    "ExecutiveSummary.csv",
    "OptimizationSummary.txt"
  ],
  "optional": [
    "LicenseGroups.csv",
    "ServicePlanDetail.csv",
    "CopilotTrend.csv"
  ],
  "deliverables": [
    "OptimizationHeatmap.html",
    "RemediationPlan.html",
    "LicenseAssessment.xlsx"
  ],
  "matrix": {
    "legacyV1": "AuditProbe",
    "legacyV2": "Upgrade",
    "capableV1": "AuditProbe",
    "capableV2": "Review",
    "invalid": "Reject"
  },
  "moduleFiles": [
    "modules/AssessmentText.psm1",
    "modules/AuditLogCollection.psm1",
    "modules/CaConsultantDiagnostics.psm1",
    "modules/Classes.psm1",
    "modules/ComplianceCollection.psm1",
    "modules/Connection.psm1",
    "modules/ConsultantReview.psm1",
    "modules/ConsultantReviewWorkbook.psm1",
    "modules/DocxFinalize.psm1",
    "modules/EntraCollection.psm1",
    "modules/ExcelWriter.psm1",
    "modules/ExoCollection.psm1",
    "modules/GraphCollection.psm1",
    "modules/Helpers.psm1",
    "modules/OutputWriter.psm1",
    "modules/PbiActivityCollection.psm1",
    "modules/PstnCollection.psm1",
    "modules/RemediationEngine.psm1",
    "modules/RemediationText.psm1",
    "modules/ReportReproduce.psm1",
    "modules/ReportSnapshot.psm1",
    "modules/ScenarioEngine.psm1",
    "modules/SecureReports.psm1",
    "modules/SignInLogCollection.psm1",
    "modules/SkuInventory.psm1",
    "modules/SummaryEngine.psm1",
    "modules/TagDisplay.psm1",
    "modules/TargetLicense.psm1",
    "modules/UserContext.psm1"
  ]
}
'''
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),
                         '9cbd97862da40f413cc7aa3a23a6e31d4bc3ae33c3219917a7e8de4ca67f5564')
        future = contract.parse_json(text)
        self.assertEqual(future['entryPoints'], contract.ENTRIES)
        self.assertEqual(future['matrix']['legacyV2'], 'Upgrade')
        self.assertEqual(set(future['working'] + future['optional'] + future['deliverables']),
                         {'LicenseOptimization.csv', 'SkuInventory.csv', 'ExecutiveSummary.csv',
                          'OptimizationSummary.txt', 'LicenseGroups.csv', 'ServicePlanDetail.csv',
                          'CopilotTrend.csv', 'OptimizationHeatmap.html', 'RemediationPlan.html',
                          'LicenseAssessment.xlsx'})
        self.assertTrue(set(future['exports']).issubset(future['moduleFiles']))
        fixture = ContractTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        legacy = contract.validate_manifest(fixture.doc, fixture.names)
        self.assertEqual(legacy['contract'], 'loa-runtime-v1')
        self.assertIsNone(legacy['review_capability'])
        candidate = copy.deepcopy(fixture.doc)
        for key in ('schemaVersion', 'memorySourceVersion', 'entryPoints', 'moduleFiles', 'capabilities'):
            candidate[key] = future[key]
        paths = fixture.names.union(candidate['moduleFiles'])
        checked = contract.validate_manifest(candidate, paths)
        self.assertEqual(checked['contract'], 'loa-runtime-v2')
        self.assertEqual(checked['review_capability'], future['capabilities']['consultantReview'])
        for field in ('version', 'privateSchema', 'module'):
            for bad in (True, 1.0, '1', 2, None):
                invalid = copy.deepcopy(candidate)
                review = invalid['capabilities']['consultantReview']
                if bad is None:
                    del review[field]
                else:
                    review[field] = bad
                with self.subTest(field=field, bad=bad), self.assertRaisesRegex(ValueError, 'capability'):
                    contract.validate_manifest(invalid, paths)
        for missing in future['moduleFiles']:
            invalid = copy.deepcopy(candidate)
            invalid['moduleFiles'].remove(missing)
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                contract.validate_manifest(invalid, paths - {missing})
        invalid = dict(candidate)
        del invalid['capabilities']
        for row in (invalid, dict(candidate, capabilities={}),
                    dict(candidate, schemaVersion=1), dict(candidate, schemaVersion=3),
                    dict(candidate, memorySourceVersion=2),
                    dict(candidate, entryPoints=dict(contract.ENTRIES, apply='Apply.ps1')),
                    dict(candidate, capabilities=dict(candidate['capabilities'], extra={})),
                    dict(candidate, moduleFiles=candidate['moduleFiles'] + ['modules/Unexpected.psm1'])):
            with self.subTest(keys=row.keys()), self.assertRaises(ValueError):
                contract.validate_manifest(row, paths | set(row['moduleFiles']))

        fixture.doc, fixture.names = candidate, paths
        fixture.write_tree()
        module = fixture.root/checked['review_capability']['module']
        module.write_bytes(b'# fixture\n')
        fixture.git('init','-q')
        fixture.git('config','core.autocrlf','true')
        commit = fixture.commit()
        self.assertEqual(contract.check_revision(fixture.root, commit, Path(__file__).parent)['contract'],
                         'loa-runtime-v2')
        import shutil
        snapshot = fixture.root/'build/runtime-source'
        shutil.copytree(fixture.root, snapshot, ignore=shutil.ignore_patterns('.git', 'build'))
        for source, target in [(contract.MANIFEST, 'source-runtime-contract.json'),
                               (contract.EXPORTER, 'export-runtime.ps1')]:
            shutil.copyfile(fixture.root/source, snapshot.parent/target)
        contract.verify_revision_export(fixture.root, commit, snapshot, checked)
        name = checked['review_capability']['module']
        (snapshot/name).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            contract.verify_revision_export(fixture.root, commit, snapshot, checked)
        original = (fixture.root/name).read_bytes()
        (fixture.root/name).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'checkout differs'):
            contract.verify_revision_export(fixture.root, commit, snapshot, checked)
        (fixture.root/name).write_bytes(original)
        (snapshot/name).write_bytes(original)
        contract.verify_revision_export(fixture.root, commit, snapshot, checked)
        module.write_bytes(b'# fixture\r\n')
        self.assertEqual(fixture.git('diff','--name-only',commit,'--',name),'')
        (snapshot/name).write_bytes(module.read_bytes())
        with self.assertRaisesRegex(ValueError,'Runtime copy differs'):
            contract.verify_revision_export(fixture.root, commit, snapshot, checked)
        inputs = fixture.root/'build/inputs'
        contract.stage_review_inputs(fixture.root, commit, inputs, checked)
        self.assertEqual((inputs/name).read_bytes(),original)
        self.assertEqual(module.read_bytes(),b'# fixture\r\n')
        shutil.copyfile(inputs/name, snapshot/name)
        contract.verify_revision_export(fixture.root, commit, snapshot, checked)

if __name__=='__main__':unittest.main()
