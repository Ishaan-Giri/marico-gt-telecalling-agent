"""The private .env loader: keys reach the environment, never the output, and the terminal wins."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import load_env


class LoadEnv(unittest.TestCase):
    def load(self, text, environ=None):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / '.env'
            path.write_text(text)
            with mock.patch.dict(os.environ, environ or {}, clear=True):
                names = load_env(path)
                return names, dict(os.environ)

    def test_reads_plain_quoted_and_exported_values(self):
        names, env = self.load('# comment\nSARVAM_API_KEY=abc\nexport ANTHROPIC_API_KEY="xyz"\nOTHER=\'q\'\n')
        self.assertEqual(names, ['SARVAM_API_KEY', 'ANTHROPIC_API_KEY', 'OTHER'])
        self.assertEqual((env['SARVAM_API_KEY'], env['ANTHROPIC_API_KEY'], env['OTHER']), ('abc', 'xyz', 'q'))

    def test_blank_values_and_junk_lines_are_skipped(self):
        names, env = self.load('SARVAM_API_KEY=\nnot a setting\n1BAD=x\n')
        self.assertEqual(names, [])
        self.assertNotIn('SARVAM_API_KEY', env)

    def test_terminal_setting_wins(self):
        names, env = self.load('SARVAM_API_KEY=from-file\n', {'SARVAM_API_KEY': 'from-terminal'})
        self.assertEqual(names, [])
        self.assertEqual(env['SARVAM_API_KEY'], 'from-terminal')

    def test_missing_file_is_fine(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(load_env(Path('/nonexistent/.env')), [])
