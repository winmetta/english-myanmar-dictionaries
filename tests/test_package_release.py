import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from src import package_release


class PackageReleaseTest(unittest.TestCase):
    def test_package_has_version_and_neutral_wording(self):
        if shutil.which('zstd') is None:
            self.skipTest('zstd is not installed')
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / 'd.db'
            db = sqlite3.connect(database)
            db.execute('CREATE TABLE meta(key TEXT, value TEXT)')
            db.execute('CREATE TABLE entries(headword TEXT)')
            db.execute('CREATE TABLE sense_explanations(headword TEXT)')
            db.execute("INSERT INTO entries VALUES('a')")
            db.commit()
            db.close()
            out = Path(tmp) / 'out'
            package_release.package(database, out)
            manifest = json.loads((out / 'manifest.json').read_text(encoding='utf-8'))
            version = package_release.read_version()
            self.assertEqual(manifest['version'], version)
            self.assertEqual(manifest['format'], 'english-myanmar-dictionary-v1')
            self.assertEqual(manifest['archive'], f'english-myanmar-dictionary-{version}.db.zst')
            self.assertNotIn('pilot', json.dumps(manifest).lower().replace('pilot_sha256', ''))
            self.assertIn(version, (out / 'RELEASE_NOTES.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
