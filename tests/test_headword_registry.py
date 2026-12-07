import gzip
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from baseline import copy_baseline
from src.headword_registry import build
from src.archive_batch import archive


class RegistryTests(unittest.TestCase):
    def fixture(self, directory):
        data = Path(directory)/'data'
        copy_baseline(data)
        path = data/'candidates'/'wiktionary-en-2026-10-01.jsonl.gz'
        batch = json.loads((data/'batches'/'daily-us-001.json').read_text(encoding='utf-8'))
        words = {item['headword'] for item in batch['senses']} | {'bank', 'a non-ornagai example'}
        with gzip.open(path, 'wt', encoding='utf-8') as stream:
            for word in sorted(words):
                stream.write(json.dumps(word)+'\n')
        meta_path = data/'candidates'/'wiktionary-en-2026-10-01.metadata.json'
        meta = json.loads(meta_path.read_text())
        meta['headwords_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
        meta['headword_count'] = len(words)
        meta_path.write_text(json.dumps(meta))
        return data

    def test_ngsl_checksum_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            data = self.fixture(directory)
            path = data/'candidates'/'ngsl-1.2.jsonl'
            with path.open('a', encoding='utf-8') as stream:
                stream.write('{}\n')
            with self.assertRaisesRegex(ValueError, 'NGSL headword checksum mismatch'):
                build(data, Path(directory)/'registry.db')

    def test_duplicate_selection_keeps_original_generation_batch(self):
        with tempfile.TemporaryDirectory() as directory:
            data = self.fixture(directory)
            batch = json.loads((data/'batches'/'daily-us-001.json').read_text(encoding='utf-8'))
            batch['batch_id'] = 'later-batch'
            (data/'batches'/'later.json').write_text(json.dumps(batch), encoding='utf-8')
            output = Path(directory)/'registry.db'
            build(data, output)
            with closing(sqlite3.connect(output)) as db:
                self.assertEqual(db.execute("SELECT batch_id FROM senses WHERE headword='apple'").fetchone()[0], 'daily-us-001')
                self.assertEqual(db.execute("SELECT processing_status FROM batch_senses WHERE batch_id='later-batch' AND headword='apple'").fetchone()[0], 'generated')

    def test_sources_and_generated_senses(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'registry.db'
            data = self.fixture(directory)
            build(data, output)
            with closing(sqlite3.connect(output)) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertEqual(db.execute('SELECT count(*) FROM senses').fetchone()[0], 83)
                self.assertEqual(db.execute("SELECT count(*) FROM batch_senses WHERE processing_status='generated'").fetchone()[0], 30)
                self.assertEqual(db.execute("SELECT count(*) FROM headword_sources WHERE headword='apple'").fetchone()[0], 2)
                self.assertEqual(db.execute("SELECT source,match_type FROM headword_sources WHERE headword='a non-ornagai example'").fetchone(), ('wiktionary','exact'))
                self.assertEqual(db.execute("SELECT ngsl_rank FROM master_headwords WHERE headword='the'").fetchone(), (1,))
                self.assertEqual(db.execute("SELECT source,match_type FROM headword_sources WHERE headword='the' AND source='ngsl'").fetchone(), ('ngsl','exact'))
                self.assertEqual(db.execute('SELECT count(*) FROM ngsl_ranks').fetchone()[0], 2809)
                self.assertEqual(db.execute('SELECT headword FROM master_headwords ORDER BY ngsl_rank IS NULL, ngsl_rank, headword LIMIT 1').fetchone(), ('the',))
                self.assertEqual(db.execute("SELECT processing_status,entry_review_status,explanation_review_status,batch_id FROM senses WHERE headword='apple'").fetchone(), ('generated','unreviewed','unreviewed','daily-us-001'))
                self.assertEqual(db.execute("SELECT count(*) FROM senses WHERE headword='bad'").fetchone()[0], 2)
            with self.assertRaises(FileExistsError):
                build(data, output)

    def test_original_responses_and_request_are_preserved(self):
        path = Path('dist/daily-us-001-review.db')
        if not path.exists():
            self.skipTest('local generation review database is unavailable')
        records = [json.loads(line) for line in Path('data/entries/daily-us-001.jsonl').read_text(encoding='utf-8').splitlines()]
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            for record in records:
                word, index = record['entry']['headword'], record['entry']['sense_index']
                row = db.execute('SELECT request_text,envelope_text FROM generation_responses WHERE headword=? AND sense_index=?', (word,index)).fetchone()
                self.assertEqual(row, (record['request']['prompt'], record['response_envelope_original']))
                original = db.execute('SELECT raw_response FROM sense_explanations WHERE headword=? AND sense_index=?', (word,index)).fetchone()[0]
                self.assertEqual(original, record['explanation']['raw_response'])

    def test_archive_preserves_distinct_editorial_values(self):
        source = Path('dist/daily-us-001-review.db')
        if not source.exists():
            self.skipTest('local generation review database is unavailable')
        with tempfile.TemporaryDirectory() as directory:
            database, output = Path(directory)/'review.db', Path(directory)/'records.jsonl'
            with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as old, closing(sqlite3.connect(database)) as db:
                old.backup(db)
                with db:
                    db.execute('ALTER TABLE entries ADD COLUMN burmese_translation TEXT')
                    db.execute('ALTER TABLE entries ADD COLUMN original_translation TEXT')
                    db.execute('ALTER TABLE entries ADD COLUMN review_status TEXT')
                    db.execute('ALTER TABLE entries ADD COLUMN original_english_sense TEXT')
                    db.execute('ALTER TABLE entries ADD COLUMN usage_note TEXT')
                    db.execute("UPDATE entries SET burmese_translation='edited', original_translation='original', review_status='entry_reviewed', original_english_sense=english_sense, usage_note='entry note'")
            archive(database, output)
            record = json.loads(output.read_text(encoding='utf-8').splitlines()[0])
            self.assertEqual((record['entry']['burmese_translation'], record['entry']['original_translation'], record['entry']['review_status'], record['entry']['usage_note']), ('edited','original','entry_reviewed','entry note'))
            self.assertEqual(record['explanation']['review_status'], 'unreviewed')
            self.assertNotEqual(record['explanation']['usage_note'], 'entry note')


if __name__ == '__main__':
    unittest.main()
