import gzip
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch, Mock
from src.generate_senses import run
from src.pilot_from_dump import build
from src.run_manifest import initialize_manifest


class GenerationTests(unittest.TestCase):
    def test_resume_reuses_envelope_and_rejects_model_change(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); source=root/'input.db'; directory=root/'responses'; directory.mkdir()
            with closing(sqlite3.connect(source)) as db, db:
                db.execute('CREATE TABLE entries (headword TEXT,sense_index INTEGER,part_of_speech TEXT,english_sense TEXT)')
                db.execute('INSERT INTO entries VALUES (?,?,?,?)',('water',0,'noun','liquid'))
            initialize_manifest(source,directory,'model-a')
            response={'headword':'water','part_of_speech':'noun','english_sense':'liquid',
                      'burmese_translation':'ရေ','burmese_sense':'အရည်','usage_note':''}
            (directory/'7761746572-0.envelope.json').write_text(json.dumps({'status':'SUCCESS','response':json.dumps(response,ensure_ascii=False)}),encoding='utf-8')
            with patch('src.generate_senses.subprocess.run', side_effect=AssertionError('unexpected request')):
                run(source,directory,'model-a',data=root/'data',run_roots=[root])
                with self.assertRaises(ValueError): run(source,directory,'model-b',data=root/'data',run_roots=[root])
            self.assertEqual(json.loads((directory/'7761746572-0.json').read_text())['burmese_sense'],'အရည်')

    def test_malformed_cli_stdout_is_preserved_without_retry(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'input.db';directory=root/'responses'
            with closing(sqlite3.connect(source)) as db, db:
                db.execute('CREATE TABLE entries (headword TEXT,sense_index INTEGER,part_of_speech TEXT,english_sense TEXT)')
                db.execute('INSERT INTO entries VALUES (?,?,?,?)',('water',0,'noun','liquid'))
            with patch('src.generate_senses.subprocess.run',return_value=Mock(returncode=0,stdout='not json')) as call:
                with self.assertRaises(json.JSONDecodeError): run(source,directory,'model-a',data=root/'data',run_roots=[root])
                with self.assertRaises(json.JSONDecodeError): run(source,directory,'model-a',data=root/'data',run_roots=[root])
                self.assertEqual(call.call_count,1)
            self.assertEqual(json.loads((directory/'7761746572-0.process.json').read_text())['stdout'],'not json')

    def test_raw_dump_selects_only_burmese_translation_entries(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/'raw.gz'; out=Path(d)/'words.json'
            entries=[{'lang_code':'en','word':'water','pos':'noun','translations':[{'code':'my','word':'ရေ'}]},
                     {'lang_code':'en','word':'hello','pos':'intj','translations':[{'code':'fr','word':'salut'}]}]
            with gzip.open(source,'wt',encoding='utf-8') as f:
                for entry in entries: f.write(json.dumps(entry,ensure_ascii=False)+'\n')
            self.assertEqual(build(source,'2026-10-01',out),1)
            self.assertEqual(json.loads(out.read_text())['headwords'][0]['headword'],'water')

if __name__ == '__main__': unittest.main()
