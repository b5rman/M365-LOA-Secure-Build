import unittest, tempfile, json, base64
from pathlib import Path
from release_licence import apply_licence_contract

import html, re, runpy, zipfile
from secure_release import PUBLIC_FILES, write_checksums, publish_package

CAPABILITY={'version':1,'privateSchema':1,'module':'modules/ConsultantReview.psm1'}

def guide_fixture(temp):
    build=Path(temp)/'build'; (build/'launcher').mkdir(parents=True)
    source=Path(__file__).resolve().parent
    tool=Path(temp)/'tool'; (tool/'licence-service/native').mkdir(parents=True)
    (tool/'licence-service/native/LicenceClient.cs').write_bytes((source/'licence-service/native/LicenceClient.cs').read_bytes())
    (tool/'licence-service/client-config.json').write_text(json.dumps({'version':1,'endpoint':'https://example.invalid/v1/validate','publicKeySpki':base64.b64encode(bytes(91)).decode()}))
    for name in ['launcher/Program.cs','pack.py','COLLEAGUE-README.md','render-instructions.py','instructions-template.html','instructions-fonts.css']:
        (build/name).write_text((source/name).read_text(encoding='utf-8-sig'),encoding='utf-8')
    theme=build/'runtime-source/postprocess/M365-Heatmap.ps1'
    theme.parent.mkdir(parents=True)
    theme.write_text(':root{\n}\n:root[data-theme="light"]{\n}\n<img src="data:image/png;base64,AAAA" alt="EASI">')
    return tool,build

def guide_zip(root,review):
    tool,build=guide_fixture(root)
    licensing=apply_licence_contract(tool,build,CAPABILITY if review else None)
    metadata={'product':'M365-LOA Secure','version':'1.0.0','licensing':licensing,
              'runtime_contract':'loa-runtime-v2' if review else 'loa-runtime-v1'}
    if review:metadata.update(capabilities={'consultantReview':CAPABILITY},review_menu_version=1)
    (build/'release-input.json').write_text(json.dumps(metadata))
    runpy.run_path(str(build/'render-instructions.py'))['render']()
    package=root/'candidate/M365-LOA-Secure'
    for name in PUBLIC_FILES-{'SHA256SUMS.txt'}:
        path=package/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(b'fixture')
    (package/'RELEASE.json').write_text(json.dumps(metadata))
    (package/'README.md').write_bytes((build/'COLLEAGUE-README.md').read_bytes())
    (package/'INSTRUCTIONS.html').write_bytes((build/'INSTRUCTIONS.html').read_bytes())
    write_checksums(package)
    return publish_package(package.parent,root/'published')

def check_guide(test,path,review,included):
    with zipfile.ZipFile(path) as archive:
        readme=archive.read('M365-LOA-Secure/README.md').decode()
        page=archive.read('M365-LOA-Secure/INSTRUCTIONS.html').decode()
    test.assertEqual(readme.count('## Licence key required'),1)
    test.assertEqual(page.count('<h2 id="licence-key-required">Licence key required</h2>'),1)
    subtitle=('Start an assessment, check any private questions and share the three customer reports.'
              if review else 'Set up the customer, run the audit and review the findings before sharing the reports.')
    test.assertIn(f'<p class="subtitle">{subtitle}</p>',page)
    label='Customer reports'
    test.assertIn(f'href="#open-the-reports"><span class="label">{label}</span>',page)
    test.assertIn('internal support',page)
    tabs=re.findall(r'<a class="tab-btn[^"]*" href="#([^"]+)"[^>]*>([^<]+)</a>',page)
    test.assertEqual(tabs,[('overview','Overview'),('prerequisites','Prerequisites'),
        ('customer-app-registration','App registration'),('required-enable-power-bi-admin-api-access','Power BI access'),
        ('required-import-the-customer-certificate-before-running-an-audit','Certificate'),
        ('run','Run assessment' if review else 'Run audit'),
        *([('consultant-review','Consultant review')] if review else []),
        ('open-the-reports','Customer reports' if review else 'Reports'),('licence-key-required','Licence')])
    test.assertEqual(re.findall(r'<h2 id="([^"]+)">',page),[target for target,_ in tabs[1:]])
    test.assertIn('class="kpi good" href="#open-the-reports"',page)
    test.assertEqual(page.count('aria-label="Review results and next steps"'),int(review))
    for text in [readme,html.unescape(page)]:
        wording=('An internet connection is required for each audit, review validation and Apply.' if review
                 else 'An internet connection is required when starting an audit.')
        test.assertEqual(text.count(wording),1)
        test.assertEqual(text.count('Keep the included'),int(included))
        test.assertEqual(text.count('Place the separately supplied'),int(not included))
        for name in ('OptimizationHeatmap_<timestamp>.html','LicenseAssessment_<timestamp>.xlsx','RemediationPlan_<timestamp>.html'):
            test.assertIn('M365_'+name,text)
        for marker in ('Start new assessment','Continue an existing review','Review queue',
                       'ConsultantReview.xlsx','Never send the private folder',
                       'Group match code','Known evidence',"Read-Host 'Archived group object ID'",
                       'GetBytes("$run/$id")','.Substring(0,32).ToLowerInvariant()'):
            test.assertEqual(text.count(marker),int(review),marker)
        for command in ('--apply-review','--validate-review','-ConsultantReviewRoot'):
            test.assertNotIn(command,text)
    test.assertEqual(page.count('audit starts automatically'),int(not review))
    if review:
        test.assertLess(page.index('Start new assessment'),page.index('ConsultantReview.xlsx'))
        test.assertLess(page.index('Save the workbook and close Excel.'),page.index('Continue an existing review'),
                        'Close Excel before continuing')
        test.assertLess(page.index('checks the answers automatically'),page.index('Generate updated reports'))
        test.assertLess(page.index('Generate updated reports'),page.index('<h2 id="open-the-reports"'))

class LicenceReleaseTests(unittest.TestCase):
    def test_command_based_review_guide(self):
        with tempfile.TemporaryDirectory() as temp:
            tool,build=guide_fixture(temp)
            apply_licence_contract(tool,build,CAPABILITY)
            guide=build/'COLLEAGUE-README.md'
            text=guide.read_text(encoding='utf-8')
            commands='-ConsultantReviewRoot --validate-review --apply-review Review queue ConsultantReview.xlsx'
            guide.write_text(text[:text.index('## Run')]+ '## Run\n\n'+commands+'\n\n'+
                             text[text.index('## Open the reports'):],encoding='utf-8')
            metadata={'capabilities':{'consultantReview':CAPABILITY},'runtime_contract':'loa-runtime-v2'}
            release=build/'release-input.json'
            release.write_text(json.dumps(metadata))
            render=runpy.run_path(str(build/'render-instructions.py'))['render']
            page=render().read_text(encoding='utf-8')
            self.assertIn('--apply-review',page)
            self.assertNotIn('href="#consultant-review"',page)
            self.assertIn('href="#run">Run audit',page)
            for version in (1,True,None,2):
                release.write_text(json.dumps(dict(metadata,review_menu_version=version)))
                with self.assertRaises(ValueError):render()

    def test_menu_guide(self):
        with tempfile.TemporaryDirectory() as temp:
            path=guide_zip(Path(temp),True)
            with zipfile.ZipFile(path) as archive:
                page=archive.read('M365-LOA-Secure/INSTRUCTIONS.html').decode()
            self.assertIn('href="#consultant-review"',page)
            self.assertNotIn('audit starts automatically',page)
            self.assertNotIn('Double-clicking leaves review off',page)

    def test_close_workbook_instruction_precedes_continue(self):
        with tempfile.TemporaryDirectory() as temp:
            path=guide_zip(Path(temp),True)
            check_guide(self,path,True,False)
            with zipfile.ZipFile(path) as archive:
                files={name:archive.read(name) for name in archive.namelist()}
            key='M365-LOA-Secure/INSTRUCTIONS.html'
            sentence=b'Save the workbook and close Excel.'
            self.assertEqual(files[key].count(sentence),1)
            files[key]=files[key].replace(sentence,b'').replace(b'</body>',sentence+b'</body>')
            with zipfile.ZipFile(path,'w') as archive:
                for name,data in files.items():archive.writestr(name,data)
            with self.assertRaisesRegex(AssertionError,'Close Excel before continuing'):
                check_guide(self,path,True,False)

    def test_gate_precedes_runtime_and_fixture_bypass_is_build_only(self):
        with tempfile.TemporaryDirectory() as temp:
            tool,build=guide_fixture(temp)
            apply_licence_contract(tool,build)
            program=(build/'launcher/Program.cs').read_text()
            self.assertLess(program.index('if (!check) LicenceClient.Require'),program.index('using MemoryStream plaintext'))
            self.assertLess(program.index('if (cancelled) throw new OperationCanceledException();'),program.index('if (!check) LicenceClient.Require'))
            self.assertIn('--licence-check',program)
            self.assertIn('internal static class LicenceClient',program)
            self.assertNotIn('SIGNING_JWK',program)
            pack=(build/'pack.py').read_text()
            self.assertIn('if fixture or report_fixture:',pack)
            self.assertIn('LicenceClient.Require',pack)
            self.assertIn('LOA-Licence.key',(build/'COLLEAGUE-README.md').read_text(encoding='utf-8'))
    def test_base_guide_variants(self):
        for review in (False,True):
            with self.subTest(review=review),tempfile.TemporaryDirectory() as temp:
                check_guide(self,guide_zip(Path(temp),review),review,False)
                program=(Path(temp)/'build/launcher/Program.cs').read_text(encoding='utf-8')
                self.assertEqual(program.count('internet access are required for each audit, review validation and Apply.'),int(review))
                self.assertEqual(program.count('&& !check && !probe && !licenceCheck)'),1)

    def test_guide_cannot_promote_a_legacy_build(self):
        with tempfile.TemporaryDirectory() as temp:
            tool,build=guide_fixture(temp)
            apply_licence_contract(tool,build,CAPABILITY)
            (build/'release-input.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'verified runtime'):
                runpy.run_path(str(build/'render-instructions.py'))['render']()

    def test_anchor_drift_fails(self):
        for filename,anchor in [('launcher/Program.cs','&& !check && !probe)'),
                                ('render-instructions.py',"'Run audit', 'Reports']"),
                                ('COLLEAGUE-README.md','<!-- review-reports -->')]:
            for count in (0,2):
                with self.subTest(anchor=anchor,count=count),tempfile.TemporaryDirectory() as temp:
                    tool,build=guide_fixture(temp)
                    path=build/filename
                    path.write_text(path.read_text(encoding='utf-8').replace(anchor,anchor*count),encoding='utf-8')
                    with self.assertRaises(ValueError):apply_licence_contract(tool,build,CAPABILITY)

    def test_missing_configuration_fails_before_mutation(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(Exception):apply_licence_contract(Path(temp),Path(temp))

if __name__=='__main__':unittest.main()
