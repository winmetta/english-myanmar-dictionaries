import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from src.import_single import import_batch, import_results, validate_response
from src.run_manifest import initialize_manifest
from src.export_json import export
from src.prompt import make_prompt


def save_response(directory, word, index, response):
    stem=f'{word.encode().hex()}-{index}'
    (directory/f'{stem}.json').write_text(json.dumps(response,ensure_ascii=False),encoding='utf-8')
    envelope={'status':'SUCCESS','response':json.dumps(response,ensure_ascii=False)}
    (directory/f'{stem}.envelope.json').write_text(json.dumps(envelope,ensure_ascii=False),encoding='utf-8')
    request='Answer directly with JSON. Do not use tools, create plans, read or change files. '+make_prompt(word,response['part_of_speech'],response['english_sense'])
    (directory/f'{stem}.request.txt').write_text(request,encoding='utf-8')


class SingleSenseTests(unittest.TestCase):
    def setUp(self):
        self.expected = {'headword': 'water', 'part_of_speech': 'noun', 'english_sense': 'liquid'}
        self.result = {**self.expected, 'burmese_translation': 'ရေ', 'burmese_sense': 'သောက်သုံးနိုင်သော အရည်', 'usage_note': ''}

    def test_validation_and_uncertainty(self):
        validate_response(self.expected, self.result)
        for altered in ({**self.result, 'english_sense':'other'}, {**self.result, 'burmese_sense':'water'},
                        {**self.result, 'burmese_sense':None}, {k:v for k,v in self.result.items() if k != 'burmese_sense'}):
            with self.assertRaises(ValueError): validate_response(self.expected, altered)
        validate_response(self.expected, {**self.result, 'burmese_sense':None, 'usage_note':'uncertain'})

    def test_batch_preflight_and_registry_failure_preserve_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); data = root/'data'; entries = data/'entries'; entries.mkdir(parents=True)
            review = root/'review.db'; archive = entries/'batch.jsonl'; registry = root/'registry.db'
            registry.write_text('existing', encoding='utf-8')
            with patch('src.import_single.import_results') as importer:
                with self.assertRaises(FileExistsError):
                    import_batch('source', 'responses', 'model', (review, archive, registry), data)
                importer.assert_not_called()
            self.assertEqual(registry.read_text(encoding='utf-8'), 'existing')
            registry = root/'fresh.db'
            with patch('src.import_single.import_results', side_effect=lambda *args: review.write_text('review')), \
                 patch('src.archive_batch.archive', side_effect=lambda *args: archive.write_text('records')), \
                 patch('src.headword_registry.build', side_effect=ValueError('bad data')):
                with self.assertRaisesRegex(RuntimeError, 'Batch archived.*registry build failed'):
                    import_batch('source', 'responses', 'model', (review, archive, registry), data)
            self.assertEqual(review.read_text(), 'review')
            self.assertEqual(archive.read_text(), 'records')

    def test_incremental_import_keeps_existing_review(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); source=d/'old.db'; out=d/'new.db'; results=d/'responses'; results.mkdir()
            with closing(sqlite3.connect(source)) as db, db:
                db.executescript("""CREATE TABLE entries (headword TEXT, sense_index INTEGER, part_of_speech TEXT, english_sense TEXT, PRIMARY KEY(headword,sense_index));
                    CREATE TABLE meta (key TEXT PRIMARY KEY,value TEXT);
                    CREATE TABLE headwords (headword TEXT,source_json TEXT);
                    CREATE TABLE sense_explanations (headword TEXT,sense_index INTEGER,burmese_sense TEXT,suggested_translation TEXT,usage_note TEXT,response_sha256 TEXT,raw_response TEXT,model TEXT,review_status TEXT,PRIMARY KEY(headword,sense_index));""")
                db.executemany('INSERT INTO entries VALUES (?,?,?,?)',[('water',0,'noun','liquid'),('water',1,'verb','give water')])
                db.execute('INSERT INTO sense_explanations VALUES (?,?,?,?,?,?,?,?,?)',('water',0,'ပြင်ထားသည်','ရေ','edited','old-hash','old response','old-model','reviewed'))
                db.execute('INSERT INTO meta VALUES (?,?)',('explanation_source_sha256','old-source'))
            initialize_manifest(source,results,'new-model')
            new={'headword':'water','part_of_speech':'verb','english_sense':'give water','burmese_translation':'ရေလောင်းသည်','burmese_sense':'အပင်ကို ရေလောင်းသည်','usage_note':''}
            save_response(results,'water',1,new)
            import_results(source,results,'new-model',out)
            with closing(sqlite3.connect(out)) as db:
                self.assertEqual(db.execute('SELECT burmese_sense,raw_response,model,review_status FROM sense_explanations WHERE sense_index=0').fetchone(),('ပြင်ထားသည်','old response','old-model','reviewed'))
                self.assertEqual(db.execute('SELECT model FROM sense_explanations WHERE sense_index=1').fetchone()[0],'new-model')
                self.assertEqual(db.execute("SELECT value FROM meta WHERE key='explanation_source_sha256'").fetchone()[0],'old-source')
                self.assertEqual(db.execute('SELECT requested_model,imported_count FROM generation_runs').fetchone(),('new-model',1))
                self.assertEqual(db.execute('SELECT requested_model FROM generation_responses').fetchone()[0],'new-model')
                answer,checksum=db.execute('SELECT original_answer_text,original_answer_sha256 FROM generation_responses').fetchone()
                import hashlib
                self.assertEqual(json.loads(answer),new)
                self.assertEqual(hashlib.sha256(answer.encode()).hexdigest(),checksum)
            preview=d/'preview.json';export(out,preview)
            self.assertEqual(json.loads(preview.read_text())['generation_runs'][0]['imported_count'],1)

    def test_rejects_response_changed_after_generation(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);source=d/'source.db';responses=d/'responses';responses.mkdir()
            with closing(sqlite3.connect(source)) as db, db:
                db.executescript('CREATE TABLE entries (headword TEXT,sense_index INTEGER,part_of_speech TEXT,english_sense TEXT); CREATE TABLE meta (key TEXT PRIMARY KEY,value TEXT);')
                db.execute('INSERT INTO entries VALUES (?,?,?,?)',('water',0,'noun','liquid'))
            initialize_manifest(source,responses,'model')
            save_response(responses,'water',0,self.result)
            changed={**self.result,'burmese_sense':'ပြင်ထားသည်'}
            (responses/'7761746572-0.json').write_text(json.dumps(changed,ensure_ascii=False),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'differs from successful envelope'):
                import_results(source,responses,'model',d/'out.db')
            self.assertFalse((d/'out.db').exists())

    def test_import_preserves_original_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); source=d/'old.db'; out=d/'new.db'; results=d/'responses'; results.mkdir()
            with closing(sqlite3.connect(source)) as db, db:
                db.executescript('CREATE TABLE entries (headword TEXT, sense_index INTEGER, part_of_speech TEXT, english_sense TEXT, PRIMARY KEY(headword,sense_index)); CREATE TABLE meta (key TEXT PRIMARY KEY,value TEXT); CREATE TABLE headwords (headword TEXT, source_json TEXT);')
                db.execute('INSERT INTO entries VALUES (?,?,?,?)',('water',0,'noun','liquid'))
            initialize_manifest(source, results, 'example-model')
            save_response(results,'water',0,self.result)
            import_results(source,results,'example-model',out)
            with closing(sqlite3.connect(out)) as db:
                self.assertEqual(db.execute('SELECT burmese_sense,review_status FROM sense_explanations').fetchone(),('သောက်သုံးနိုင်သော အရည်','unreviewed'))
                self.assertEqual(db.execute('SELECT english_sense FROM entries').fetchone()[0], 'liquid')
                self.assertTrue(db.execute("SELECT value FROM meta WHERE key='requested_english_variety'").fetchone()[0].startswith('en-US'))
            self.assertFalse(out.with_suffix('.json').exists())
            with self.assertRaises(ValueError): import_results(source,results,'different-model',d/'wrong.db')
            with self.assertRaises(FileExistsError): import_results(source,results,'example-model',out)
            with closing(sqlite3.connect(source)) as db:
                self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='sense_explanations'").fetchone())

if __name__ == '__main__': unittest.main()
