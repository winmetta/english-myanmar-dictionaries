import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from baseline import copy_baseline

from src.prepare_batch import build, load_batch
from src.prompt import make_prompt
from src.import_single import import_results, import_batch
from src.run_manifest import initialize_manifest
from src.archive_batch import archive
from src.build_dictionary import build as build_dictionary


class PrepareBatchTests(unittest.TestCase):
    def test_wiktionary_only_batch_round_trips_to_dictionary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root/'data'
            copy_baseline(data)
            batch = {'batch_id':'wiki-only', 'senses':[
                {'headword':'smartphone','part_of_speech':'noun','english_sense':'a mobile phone with advanced features'},
                {'headword':'internet','part_of_speech':'noun','english_sense':'a worldwide computer network'},
                {'headword':'apple','part_of_speech':'noun','english_sense':'a new test sense'}]}
            batch_path = data/'batches'/'wiki-only.json'
            batch_path.write_text(json.dumps(batch),encoding='utf-8')
            source = root/'source.db'
            build(batch_path, data/'candidates'/'ornagai-v2.jsonl', data/'pilot-headwords.json', source, run_roots=[root/'runs'])
            with closing(sqlite3.connect(source)) as db:
                info = {word:json.loads(raw) for word,raw in db.execute('SELECT headword,source_json FROM headwords')}
                self.assertNotIn('ornagai', info['smartphone'])
                self.assertNotIn('ornagai', info['internet'])
                self.assertIn('ornagai', info['apple'])
                senses = list(db.execute('SELECT headword,sense_index,part_of_speech,english_sense FROM entries'))
            responses = root/'responses'; responses.mkdir()
            initialize_manifest(source,responses,'test-model')
            for word,index,pos,meaning in senses:
                result = {'headword':word,'part_of_speech':pos,'english_sense':meaning,
                    'burmese_translation':'\u101b\u1031','burmese_sense':'\u101b\u1031','usage_note':''}
                stem=f'{word.encode().hex()}-{index}'
                (responses/f'{stem}.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
                (responses/f'{stem}.envelope.json').write_text(json.dumps({'status':'SUCCESS','response':json.dumps(result,ensure_ascii=False)},ensure_ascii=False),encoding='utf-8')
                request='Answer directly with JSON. Do not use tools, create plans, read or change files. '+make_prompt(word,pos,meaning)
                (responses/f'{stem}.request.txt').write_text(request,encoding='utf-8')
            review = root/'review.db'
            archive_path = data/'entries'/'wiki-only.jsonl'
            registry = root/'registry.db'
            import_batch(source,responses,'test-model',(review,archive_path,registry),data)
            with closing(sqlite3.connect(registry)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM batch_senses WHERE batch_id='wiki-only' AND processing_status='generated'").fetchone()[0], 3)
            with self.assertRaises(FileExistsError):
                import_batch(source,responses,'test-model',(root/'another.db',archive_path,root/'another-registry.db'),data)
            self.assertFalse((root/'another.db').exists())
            release = root/'release.db'
            self.assertEqual(build_dictionary(data,release),86)
            with closing(sqlite3.connect(release)) as db:
                source_info = json.loads(db.execute("SELECT source_json FROM headwords WHERE headword='smartphone'").fetchone()[0])
                self.assertNotIn('ornagai_url', source_info)
                self.assertEqual(source_info['wiktionary_dump_sha256'], info['smartphone']['wiktionary_dump_sha256'])

    def test_daily_batch_builds_generation_input(self):
        batch = Path('data/batches/daily-us-001.json')
        candidates = Path('data/candidates/ornagai-v2.jsonl')
        pilot = Path('data/pilot-headwords.json')
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'input.db'
            self.assertEqual(build(batch, candidates, pilot, output, run_roots=[Path(directory)/'runs']), 30)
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
            for word in ('water', 'invented-not-a-match', 'sMaRtPhOnE'):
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

    def test_multiple_senses_share_a_headword(self):
        batch = {'batch_id':'multiple', 'senses':[
            {'headword':'smartphone','part_of_speech':'noun','english_sense':'first sense'},
            {'headword':'smartphone','part_of_speech':'noun','english_sense':'second sense'}]}
        with tempfile.TemporaryDirectory() as directory:
            path, output = Path(directory)/'batch.json', Path(directory)/'input.db'
            path.write_text(json.dumps(batch), encoding='utf-8')
            build(path, 'data/candidates/ornagai-v2.jsonl', 'data/pilot-headwords.json', output)
            with closing(sqlite3.connect(output)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM headwords').fetchone()[0], 1)
                self.assertEqual(db.execute('SELECT sense_index FROM entries ORDER BY sense_index').fetchall(), [(0,), (1,)])


if __name__ == '__main__':
    unittest.main()
