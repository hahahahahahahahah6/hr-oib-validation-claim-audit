import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from hr_oib_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('OIB', 'OIB number', 'Croatian OIB', 'Croatia OIB', 'Osobni identifikacijski broj', 'hr.oib'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate identification number', 'We check personal identification number', 'We validate HR'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate OIB\n```\n~~~\ncheck Croatian OIB\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.hr.oib\nstdnum.hr.oib.validate(x)', 'import stdnum.hr.oib as c\nc.is_valid(x)', 'from stdnum.hr import oib as c\nc.validate(x)', 'from stdnum.hr.oib import validate as v\nv(x)', 'validate_oib(x)', 'is_valid_hr_oib(x)', 'check_croatian_oib(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.hr.oib import validate as v\nv = other\nv(x)', 'from stdnum.hr import oib as c\nc = other\nc.validate(x)', 'validate_oib = other\nvalidate_oib(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.hu.anum', 'stdnum.gr.vat', 'stdnum.gb.vat', 'stdnum.vatin', 'stdnum.iso7064.mod_11_10'):
            package, name = module.rsplit('.', 1)
            for source in ('import %s\n%s.validate(x)' % (module, module), 'import %s as c\nc.is_valid(x)' % module, 'from %s import validate as validate_oib\nvalidate_oib(x)' % module, 'from %s import %s as c\nc.validate(x)' % (package, name)):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate OIB.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.hr.oib import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'hr_oib_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-hr-oib-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate OIB.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.hr.oib import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-hr-oib-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check OIB.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'hr_oib_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'hr_oib_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.hr
        from stdnum.hr import oib
        self.assertEqual({'oib'}, {m.name for m in pkgutil.iter_modules(stdnum.hr.__path__)})
        for name in ('compact', 'validate', 'is_valid'):
            self.assertTrue(callable(getattr(oib, name)))
        for name in ('format', 'checksum', 'calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type'):
            self.assertFalse(hasattr(oib, name), name)

    def test_valid_and_errors(self):
        from stdnum.hr import oib
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for value in ('33392005961', 'HR33392005961', 'hr33392005961', 'Hr-33392-005961', ' 33392005961 ', '３３３９２００５９６１'):
            with self.subTest(value=value):
                self.assertEqual(oib.validate(value), '33392005961')
                self.assertTrue(oib.is_valid(value))
        cases = ((InvalidFormat, ('', ' ', 'HR', '3339200596A', 'HRHR33392005961', '333_92005961', '333.92005961', '+33392005961')), (InvalidLength, ('3339200596', '333920059612')), (InvalidChecksum, ('33392005962', '00000000000', '11111111111')))
        for error, values in cases:
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        oib.validate(value)
                    self.assertFalse(oib.is_valid(value))

    def test_compact(self):
        from stdnum.hr import oib
        for value, expected in (('HR 33392005961', '33392005961'), ('hr33392005961', '33392005961'), ('HRHR33392005961', 'HR33392005961'), ('', ''), ('HR', ''), ('333_92005961', '333_92005961'), ('333.92005961', '333.92005961'), ('+33392005961', '+33392005961')):
            self.assertEqual(oib.compact(value), expected)
