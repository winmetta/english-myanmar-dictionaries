import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from src.generate_senses import run
from src.progress import fields, generation_lock, local_requests, pending_batches
from src.prompt import make_prompt
from src.run_manifest import initialize_manifest
from src.prepare_batch import load_batch


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root/'data'
        (self.data/'entries').mkdir(parents=True)
        (self.data/'batches').mkdir()
        self.sense = {'headword':'Water','part_of_speech':'noun','english_sense':'a liquid'}
        self.source = self.root/'input.db'
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute('CREATE TABLE entries (headword TEXT,sense_index INTEGER,part_of_speech TEXT,english_sense TEXT)')
            db.execute('INSERT INTO entries VALUES (?,?,?,?)', ('Water',0,'noun','a liquid'))
        self.responses = self.root/'new-run'

    def request(self, directory):
        directory.mkdir(exist_ok=True)
        path=directory/'5761746572-0.request.txt'
        path.write_text('Answer directly with JSON. Do not use tools, create plans, read or change files. '+make_prompt(**self.sense), encoding='utf-8')
        return path

    def test_archived_sense_blocks_fresh_generation(self):
        prompt = make_prompt(**self.sense)
        record={'request':{'prompt':prompt}}
        (self.data/'entries'/'previous.jsonl').write_text(json.dumps(record)+'\n')
        with patch('src.generate_senses.subprocess.run',side_effect=AssertionError('request sent')):
            with self.assertRaisesRegex(ValueError,'already archived'):
                run(self.source,self.responses,'model',self.data,[self.root])

    def test_other_pending_batch_blocks_generation(self):
        batch={'batch_id':'pending','senses':[self.sense]}
        (self.data/'batches'/'pending.json').write_text(json.dumps(batch))
        with patch('src.generate_senses.subprocess.run',side_effect=AssertionError('request sent')):
            with self.assertRaisesRegex(ValueError,'selected in another batch'):
                run(self.source,self.responses,'model',self.data,[self.root])

    def test_saved_local_request_blocks_new_run(self):
        self.request(self.root/'old-run')
        with patch('src.generate_senses.subprocess.run',side_effect=AssertionError('request sent')):
            with self.assertRaisesRegex(ValueError,'requested in a local run'):
                run(self.source,self.responses,'model',self.data,[self.root])

    def test_same_run_uncertain_request_does_not_retry(self):
        self.responses.mkdir()
        initialize_manifest(self.source,self.responses,'model')
        self.request(self.responses)
        with patch('src.generate_senses.subprocess.run',side_effect=AssertionError('request sent')):
            with self.assertRaisesRegex(ValueError,'Uncertain prior request'):
                run(self.source,self.responses,'model',self.data,[self.root])

    def test_normalization_and_batch_id_collision(self):
        self.assertEqual(fields(self.sense),fields({'headword':'water','part_of_speech':'NOUN','english_sense':' A   LIQUID '}))
        (self.data/'batches'/'pending.json').write_text(json.dumps({'batch_id':'same','senses':[self.sense]}))
        with self.assertRaisesRegex(ValueError,'Batch ID reused'):
            pending_batches(self.data,'same','not-the-hash')

    def test_corrupt_local_request_fails_closed(self):
        path=self.request(self.root/'old-run')
        path.write_text('incomplete')
        with self.assertRaisesRegex(ValueError,'Cannot verify saved request'):
            local_requests([self.root])

    def test_preparation_rejects_other_batches_and_local_requests(self):
        batch={'batch_id':'new','senses':[self.sense]}
        batch_path=self.root/'new.json'
        batch_path.write_text(json.dumps(batch))
        pilot=self.data/'pilot.json'
        other=self.data/'batches'/'pending.json'
        other.write_text(json.dumps({'batch_id':'other','senses':[self.sense]}))
        with self.assertRaisesRegex(ValueError,'selected in another batch'):
            load_batch(batch_path,self.data/'candidates.jsonl',pilot,[self.root])
        other.unlink()
        self.request(self.root/'old-run')
        with self.assertRaisesRegex(ValueError,'requested in a local run'):
            load_batch(batch_path,self.data/'candidates.jsonl',pilot,[self.root])

    def test_concurrent_generation_fails_closed(self):
        with generation_lock(self.root):
            with self.assertRaisesRegex(ValueError,'Another generation run'):
                run(self.source,self.responses,'model',self.data,[self.root])

    def test_duplicate_normalized_senses_never_send_requests(self):
        duplicate={'headword':'Water','part_of_speech':'NOUN','english_sense':' A  LIQUID '}
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute('INSERT INTO entries VALUES (?,?,?,?)', ('Water',1,'NOUN',' A  LIQUID '))
        with patch('src.generate_senses.subprocess.run',side_effect=AssertionError('request sent')):
            with self.assertRaisesRegex(ValueError,'Duplicate sense in generation input'):
                run(self.source,self.responses,'model',self.data,[self.root])
        batch_path=self.root/'new.json'
        batch_path.write_text(json.dumps({'batch_id':'new','senses':[self.sense,duplicate]}))
        with self.assertRaisesRegex(ValueError,'Duplicate sense in batch'):
            load_batch(batch_path,self.data/'candidates.jsonl',self.data/'pilot.json',[self.root])


if __name__ == '__main__':
    unittest.main()
