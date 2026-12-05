import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from src.prepare_batch import build, load_batch
from src.prompt import make_prompt


class PrepareBatchTests(unittest.TestCase):
    def test_daily_batch_builds_generation_input(self):
        batch = Path('data/batches/daily-us-001.json')
        candidates = Path('data/candidates/ornagai-v2.jsonl')
        pilot = Path('data/pilot-headwords.json')
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'input.db'
            self.assertEqual(build(batch, candidates, pilot, output), 30)
            with closing(sqlite3.connect(output)) as db:
                rows = db.execute('SELECT headword, part_of_speech, english_sense FROM entries').fetchall()
                self.assertEqual(len(rows), 30)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM headwords').fetchone()[0], 30)
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertTrue(all('Input:' in make_prompt(*row) for row in rows))
            with self.assertRaises(FileExistsError):
                build(batch, candidates, pilot, output)

    def test_rejects_existing_pilot_and_unmatched_headword(self):
        batch = json.loads(Path('data/batches/daily-us-001.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'batch.json'
            for word in ('water', 'invented-not-a-match'):
                batch['senses'][0]['headword'] = word
                if word == 'water':
                    records = [json.loads(line) for line in Path('data/entries/pilot.jsonl').read_text(encoding='utf-8').splitlines()]
                    record = next(item for item in records if item['entry']['headword'] == 'water')
                    request = json.loads(record['request']['prompt'].rsplit('\n\nInput: ', 1)[1])
                    batch['senses'][0].update(request)
                path.write_text(json.dumps(batch), encoding='utf-8')
                with self.assertRaises(ValueError):
                    load_batch(path, 'data/candidates/ornagai-v2.jsonl', 'data/pilot-headwords.json')

    def test_new_sense_for_existing_headword_has_new_index(self):
        batch = {'batch_id':'new-sense', 'senses':[{'headword':'water', 'part_of_speech':'verb', 'english_sense':'to give water to a plant'}]}
        with tempfile.TemporaryDirectory() as directory:
            path, output = Path(directory)/'batch.json', Path(directory)/'input.db'
            path.write_text(json.dumps(batch), encoding='utf-8')
            build(path, 'data/candidates/ornagai-v2.jsonl', 'data/pilot-headwords.json', output)
            with closing(sqlite3.connect(output)) as db:
                self.assertGreater(db.execute('SELECT sense_index FROM entries').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
