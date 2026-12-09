"""Run every browser-independent UI contract under Node.js."""
import shutil
import subprocess
import unittest

from afp_lab.paths import ROOT


@unittest.skipUnless(shutil.which('node'), 'Node.js is needed for observation display contracts')
class TestSurveyOverlayWeb(unittest.TestCase):
    def test_display_contracts(self):
        result = subprocess.run(
            ['node', '--test', *map(str, sorted((ROOT/'tests/web').glob('*.test.cjs')))],
            cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
