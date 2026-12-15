"""The public Vector build starts from the example files and installs every feature patch."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXPECTED = ['vector_band installed', 'vector_events installed', 'vector_harmony installed',
            'vector_shaping installed', 'vector_feel installed', 'vector_lookahead installed',
            'cue_format installed', 'care_advisor installed (vector)']


class PublicBuildTests(unittest.TestCase):
    def test_entry_installs_every_patch_from_examples(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / 'gwendolyn'
            shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(
                '.git', '.venv*', '__pycache__', 'run', 'session_features', '*.log', 'config.json',
                'director_profile.json', 'director_voices.json', 'private_lexicon.json'))
            for name in ('config', 'director_profile', 'director_voices', 'private_lexicon'):
                shutil.copy(copy / f'{name}.example.json', copy / f'{name}.json')
            code = "import runpy; runpy.run_path('gwendolyn_vector.py', run_name='smoke'); print('ENTRY OK')"
            result = subprocess.run([sys.executable, '-c', code], cwd=copy, capture_output=True, text=True,
                                    timeout=180, env=dict(os.environ, GWENDOLYN_SESSION_MODE='vector'))
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, output[-3000:])
            self.assertIn('ENTRY OK', output)
            for line in EXPECTED:
                self.assertIn(line, output)


if __name__ == '__main__':
    unittest.main()
