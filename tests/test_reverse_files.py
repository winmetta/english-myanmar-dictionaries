import json
import tarfile
import tempfile
import unittest
from pathlib import Path

from src import reverse_files, web_files
from tests.test_web_files import make_database


class ReverseFilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def build(self, rows, **options):
        make_database(self.root / 'd.db', rows)
        manifest = reverse_files.build(self.root / 'd.db', self.root / 'out', **options)
        return manifest, self.root / 'out'

    def read(self, folder, name):
        return json.loads((folder / name).read_text(encoding='utf-8'))

    def test_alternatives_notes_and_word_starts_are_entries(self):
        self.assertEqual(reverse_files.alternatives('ကျောင်း / ကျောင်းသား (ရိုးရိုး)'), ['ကျောင်း', 'ကျောင်းသား'])
        self.assertEqual(reverse_files.alternatives('ပထမ၊ ဒုတိယ'), ['ပထမ', 'ဒုတိယ'])
        entries = reverse_files.entries_of({'burmese': 'ပြင်သစ် ကက်သလစ်ဘုန်းကြီး'})
        self.assertEqual([(e[2]) for e in entries], [0, 1])
        self.assertEqual(entries[1][0], 'ကက်သလစ်ဘုန်းကြီး')
        self.assertEqual(reverse_files.entries_of({'burmese': None}), [])

    def test_one_shard_per_first_letter_with_complete_records_and_keys(self):
        manifest, out = self.build([('run', 0, 'ပြေးသည်', 'unreviewed', 'n'), ('flee', 0, 'ပြေးသည်', 'unreviewed', 'n'),
                                    ('school', 0, 'ကျောင်း', 'unreviewed', 'n'), ('blank', 0, None, 'unreviewed', 'n')],
                                   tag='v9.9.9')
        self.assertEqual((manifest['v'], manifest['keyVersion'], manifest['release'], manifest['mock']), (1, 1, 'v9.9.9', False))
        self.assertEqual([(f['prefix'], f['file'], f['senses']) for f in manifest['files']],
                         [('က', 'u1000.json', 1), ('ပ', 'u1015.json', 2)])
        shard = self.read(out, 'u1015.json')
        self.assertEqual({s['headword'] for s in shard['senses']}, {'run', 'flee'})
        first = shard['senses'][0]
        self.assertEqual(set(first), {'id', 'headword', 'index', 'pos', 'english', 'burmese', 'explanation', 'note', 'status', 'm'})
        self.assertEqual(first['m'], [['ပြေးသည်', 'ပြေး', 0]])

    def test_ids_and_status_are_the_english_files(self):
        rows = [('bad', 0, 'မကောင်းသော', 'reviewed', 'n'), ('bag', 0, 'အိတ်', 'unreviewed', 'n'), ('x', 0, None, 'unreviewed', '')]
        make_database(self.root / 'd.db', rows)
        web_files.build(self.root / 'd.db', self.root / 'en')
        reverse_files.build(self.root / 'd.db', self.root / 'out')
        forward = {s['id']: s for p in (self.root / 'en').glob('*.json') if p.name != 'manifest.json'
                   for s in self.read(self.root / 'en', p.name)['senses'] if s['burmese']}
        manifest = self.read(self.root / 'out', 'manifest.json')
        backward = {s['id']: s for f in manifest['files'] for s in self.read(self.root / 'out', f['file'])['senses']}
        self.assertEqual(set(forward), set(backward))
        for key, sense in backward.items():
            self.assertEqual({k: v for k, v in sense.items() if k != 'm'}, forward[key])

    def test_a_large_shard_splits_by_the_next_code_point(self):
        tails = 'ခဂဃငစဆဇညဋဌ'
        rows = [(f'w{i}', 0, ('ကျ' if i % 2 else 'ကြ') + tails[i % len(tails)] + 'ဆက်', 'unreviewed', 'n') for i in range(80)]
        manifest, out = self.build(rows, max_bytes=4000)
        prefixes = {f['prefix'] for f in manifest['files']}
        self.assertTrue(all(prefix.startswith('က') and len(prefix) >= 2 for prefix in prefixes))
        self.assertGreater(len(prefixes), 1)
        self.assertEqual(sum(f['senses'] for f in manifest['files']), 80)
        for f in manifest['files']:
            self.assertLessEqual((out / f['file']).stat().st_size, 3000)
            for sense in self.read(out, f['file'])['senses']:
                self.assertTrue(all(m[0].startswith(f['prefix']) or f.get('rest') for m in sense['m']))

    def test_refuses_a_database_without_meanings_and_an_existing_folder(self):
        make_database(self.root / 'd.db', [('x', 0, None, 'unreviewed', '')])
        with self.assertRaises(ValueError):
            reverse_files.build(self.root / 'd.db', self.root / 'out')
        make_database(self.root / 'e.db', [('x', 0, 'က', 'unreviewed', '')])
        (self.root / 'taken').mkdir()
        with self.assertRaises(FileExistsError):
            reverse_files.build(self.root / 'e.db', self.root / 'taken')

    def test_archive_is_reproducible(self):
        _, out = self.build([('school', 0, 'ကျောင်း', 'unreviewed', 'n')])
        first = web_files.archive(out).read_bytes()
        (out.parent / 'out.tar.gz').unlink()
        self.assertEqual(first, web_files.archive(out).read_bytes())
        with tarfile.open(out.parent / 'out.tar.gz') as tar:
            self.assertIn('out/manifest.json', tar.getnames())


if __name__ == '__main__':
    unittest.main()
