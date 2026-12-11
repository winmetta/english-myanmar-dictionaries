import json
import sqlite3
import tarfile
import tempfile
import unittest
from pathlib import Path

from src import web_files


def make_database(path, rows):
    db = sqlite3.connect(path)
    db.executescript('''CREATE TABLE entries (headword TEXT NOT NULL, sense_index INTEGER NOT NULL,
      part_of_speech TEXT NOT NULL, english_sense TEXT NOT NULL, burmese_translation TEXT,
      original_translation TEXT, review_status TEXT NOT NULL, original_english_sense TEXT, usage_note TEXT);
      CREATE TABLE sense_explanations (headword TEXT NOT NULL, sense_index INTEGER NOT NULL,
      burmese_sense TEXT, suggested_translation TEXT, usage_note TEXT NOT NULL);''')
    for headword, index, burmese, status, note in rows:
        db.execute('INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?)',
                   (headword, index, 'noun', f'meaning of {headword}', burmese, burmese, status, None, None))
        db.execute('INSERT INTO sense_explanations VALUES (?,?,?,?,?)', (headword, index, 'ရှင်းလင်း', burmese, note))
    db.commit()
    db.close()


class WebFilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def build(self, rows, **options):
        make_database(self.root / 'd.db', rows)
        manifest = web_files.build(self.root / 'd.db', self.root / 'out', **options)
        return manifest, self.root / 'out'

    def read(self, folder, name):
        return json.loads((folder / name).read_text(encoding='utf-8'))

    def test_one_file_per_letter_in_alphabetical_order(self):
        manifest, out = self.build([('Banana', 0, 'x', 'unreviewed', 'n'), ('apple', 1, 'y', 'unreviewed', 'n'),
                                    ('apple', 0, 'z', 'unreviewed', 'n'), ('3d', 0, 'w', 'unreviewed', 'n')],
                                   tag='v9.9.9')
        self.assertEqual([(f['letter'], f['file'], f['senses']) for f in manifest['files']],
                         [('a', 'a.json', 2), ('b', 'b.json', 1), ('other', 'other.json', 1)])
        self.assertEqual((manifest['v'], manifest['release'], manifest['mock']), (1, 'v9.9.9', False))
        senses = self.read(out, 'a.json')['senses']
        self.assertEqual([(s['headword'], s['index']) for s in senses], [('apple', 0), ('apple', 1)])
        self.assertEqual(self.read(out, 'a.json')['release'], 'v9.9.9')

    def test_sense_id_is_hex_of_utf8_headword_and_index(self):
        _, out = self.build([('bad', 0, 'x', 'unreviewed', 'note')])
        self.assertEqual(self.read(out, 'b.json')['senses'][0]['id'], '626164-0')

    def test_keeps_each_records_own_status_and_nulls_and_note(self):
        _, out = self.build([('bad', 0, None, 'reviewed', 'note'), ('bag', 0, 'x', 'unreviewed', '')])
        first, second = self.read(out, 'b.json')['senses']
        self.assertEqual((first['status'], first['burmese'], first['note']), ('reviewed', None, 'note'))
        self.assertEqual((second['status'], second['note']), ('unreviewed', None))
        self.assertEqual(set(first), {'id', 'headword', 'index', 'pos', 'english', 'burmese', 'explanation', 'note', 'status'})

    def test_large_letter_is_split_by_second_letter_with_a_rest_file(self):
        rows = [(w, 0, 'x' * 40, 'unreviewed', 'n') for w in ('sa', 'sb', 'sb-b', 's', 's1', 'sa2', 'zebra')]
        manifest, out = self.build(rows, max_bytes=400)
        s_files = [f for f in manifest['files'] if f['letter'] == 's']
        self.assertEqual([(f['prefix'], f['file'], f['senses']) for f in s_files],
                         [('s', 's-rest.json', 2), ('sa', 'sa.json', 2), ('sb', 'sb.json', 2)])
        self.assertEqual([f['file'] for f in manifest['files'] if f['letter'] == 'z'], ['z.json'])
        self.assertNotIn('prefix', [f for f in manifest['files'] if f['letter'] == 'z'][0])
        for f in s_files:
            self.assertEqual(len(self.read(out, f['file'])['senses']), f['senses'])

    def test_split_parts_stay_in_alphabetical_order_even_with_accents_in_the_rest_part(self):
        rows = [(w, 0, 'x' * 40, 'unreviewed', 'n') for w in ('sa', 'sb', 's1', 'sé')]
        manifest, _ = self.build(rows, max_bytes=300)
        self.assertEqual([f['prefix'] for f in manifest['files']], ['s', 'sa', 'sb'])
        # `s1` sorts before `sa`; `sé` sorts after `sb` but shares the rest part, which starts at `s1`.
        rows = [(w, 0, 'x' * 40, 'unreviewed', 'n') for w in ('sa', 'sb', 'sé')]
        make_database(self.root / 'f.db', rows)
        manifest = web_files.build(self.root / 'f.db', self.root / 'out3', max_bytes=300)
        self.assertEqual([f['prefix'] for f in manifest['files']], ['sa', 'sb', 's'])

    def test_archive_entries_do_not_depend_on_file_modes(self):
        _, out = self.build([('bad', 0, 'x', 'unreviewed', 'n')])
        (out / 'b.json').chmod(0o600)
        with tarfile.open(web_files.archive(out)) as tar:
            self.assertEqual({m.mode for m in tar.getmembers()}, {0o644})

    def test_refuses_empty_required_fields_and_empty_data(self):
        make_database(self.root / 'd.db', [('bad', 0, 'x', '', 'n')])
        with self.assertRaisesRegex(ValueError, 'empty review_status'):
            web_files.build(self.root / 'd.db', self.root / 'out1')
        make_database(self.root / 'e.db', [])
        with self.assertRaisesRegex(ValueError, 'no senses'):
            web_files.build(self.root / 'e.db', self.root / 'out2')

    def test_does_not_overwrite_an_existing_folder(self):
        make_database(self.root / 'd.db', [('bad', 0, 'x', 'unreviewed', 'n')])
        (self.root / 'out').mkdir()
        with self.assertRaises(FileExistsError):
            web_files.build(self.root / 'd.db', self.root / 'out')

    def test_normalization_matches_the_page(self):
        self.assertEqual(web_files.normalize('  Ice  Cream '), 'ice cream')
        self.assertEqual(web_files.letter_of('Éclair'), 'other')
        self.assertEqual(web_files.letter_of('Zoo'), 'z')

    def test_archive_is_reproducible_and_lists_checksums(self):
        _, out = self.build([('bad', 0, 'x', 'unreviewed', 'n')])
        first = web_files.archive(out).read_bytes()
        (self.root / 'out.tar.gz').unlink()
        self.assertEqual(web_files.archive(out).read_bytes(), first)
        with tarfile.open(self.root / 'out.tar.gz') as tar:
            names = tar.getnames()
        self.assertIn('out/manifest.json', names)
        self.assertIn('out/SHA256SUMS', names)
        self.assertIn('out/LICENSE-DATA.md', names)


if __name__ == '__main__':
    unittest.main()
