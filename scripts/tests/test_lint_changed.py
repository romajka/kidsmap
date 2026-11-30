import unittest

from scripts.lint_changed import Diagnostic, introduced, protected_filename


class IncrementalLintTests(unittest.TestCase):
    def test_repeated_old_finding_only_covers_one_occurrence(self):
        old = [Diagnostic('F821', 'Undefined name x', 2, 4, True)]
        current = [
            Diagnostic('F821', 'Undefined name x', 10, 4, True),
            Diagnostic('F821', 'Undefined name x', 11, 4, True),
            Diagnostic('E501', 'Line too long', 12, 1, False),
        ]
        self.assertEqual(list(introduced(old, current)), current[1:])

    def test_protected_files_and_versioned_example(self):
        for path in ('src/.env', '.env.production', 'archive/file.sqlite3', 'kidsmap-key.json'):
            self.assertTrue(protected_filename(path), path)
        for path in ('.env.example', 'archive/fixture.json', 'src/catalog/models.py'):
            self.assertFalse(protected_filename(path), path)
