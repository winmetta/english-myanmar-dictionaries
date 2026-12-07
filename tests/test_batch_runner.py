import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from baseline import copy_baseline
from types import SimpleNamespace
from unittest.mock import patch

from src import batch_runner
from src.prompt import make_prompt


class BatchRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root/'data'
        for directory in ('entries', 'batches'):
            (self.data/directory).mkdir(parents=True, exist_ok=True)
        (self.data/'candidates').mkdir()
        (self.data/'candidates'/'ngsl-1.2.jsonl').write_text('fixture')
        self.roots = [self.root/'runs']
        self.records = [{'headword':'one','rank':1}, {'headword':'two','rank':2},
                        {'headword':'three','rank':3}, {'headword':'four','rank':4}]
        self.patch = patch('src.batch_runner.source_words', return_value=(self.records, {r['headword'] for r in self.records}))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.ornagai = patch('src.batch_runner.ornagai_words', return_value=([], 'fixture'))
        self.ornagai.start()
        self.addCleanup(self.ornagai.stop)

    def test_selection_excludes_archived_pending_requests_and_reservations(self):
        (self.data/'entries'/'old.jsonl').write_text(json.dumps({'request':{'prompt':make_prompt('one','noun','number')}})+'\n')
        (self.data/'batches'/'old.json').write_text(json.dumps({'batch_id':'old','senses':[{'headword':'two','part_of_speech':'noun','english_sense':'number'}]}))
        run = self.roots[0]/'old'; run.mkdir(parents=True)
        (run/'x.request.txt').write_text(make_prompt('three','noun','number'))
        selection = batch_runner.select(self.data,self.roots,'next',1)
        self.assertEqual(json.loads(selection.read_text())['headwords'], [{'headword':'four','rank':4}])
        self.assertEqual(batch_runner.progress(self.data,self.roots)['eligible_headwords'], 0)
        with self.assertRaises(ValueError):
            batch_runner.select(self.data,self.roots,'other',1)

    def test_tier_two_draws_alphabetically_after_ngsl_and_skips_processed(self):
        pool = [{'headword': w, 'ornagai_position': i} for i, w in enumerate(('apple', 'Banana', 'cherry', 'date'), 1)]
        (self.data/'entries'/'old.jsonl').write_text(json.dumps({'request': {'prompt': make_prompt('Banana', 'noun', 'fruit')}}) + '\n')
        with patch('src.batch_runner.ornagai_words', return_value=(pool, 'hash2')):
            # NGSL still has words: tier 2 is not used yet.
            first = batch_runner.select(self.data, self.roots, 'first', 4)
            self.assertEqual(json.loads(first.read_text())['source'], 'NGSL 1.2 SFI rank')
            self.assertEqual(batch_runner.progress(self.data, self.roots)['eligible_by_tier']['ornagai'], 3)
            self.records.clear()
            second = batch_runner.select(self.data, self.roots, 'second', 2)
            content = json.loads(second.read_text())
            self.assertEqual(content['tier'], 'ornagai')
            self.assertEqual([r['headword'] for r in content['headwords']], ['apple', 'cherry'])
            with patch('src.batch_runner.resolve', return_value=({}, {}, {'apple', 'Banana', 'cherry', 'date'}, set())):
                batch = json.loads(batch_runner.make_batch(self.data, self.roots, 'second').read_text())
            self.assertEqual((batch['tier'], batch['request_mode']), ('ornagai', 'headword_array_v1'))
            third = batch_runner.select(self.data, self.roots, 'third', 1)
            self.assertEqual([r['headword'] for r in json.loads(third.read_text())['headwords']], ['date'])
            with self.assertRaisesRegex(ValueError, 'current tier'):
                batch_runner.select(self.data, self.roots, 'fourth', 1)

    def test_reviewed_senses_must_match_and_block_new_conflicts(self):
        batch_runner.select(self.data,self.roots,'next',2)
        senses = self.root/'senses.json'
        senses.write_text(json.dumps([{'headword':'one','part_of_speech':'noun','english_sense':'number'}]))
        with self.assertRaisesRegex(ValueError,'exactly and in order'):
            batch_runner.make_batch(self.data,self.roots,'next',senses)
        senses.write_text(json.dumps([{'headword':w,'part_of_speech':'noun','english_sense':'number'} for w in ('one','two')]))
        path = batch_runner.make_batch(self.data,self.roots,'next',senses)
        self.assertEqual(len(json.loads(path.read_text())['senses']),2)
        with self.assertRaises((FileExistsError,ValueError)):
            batch_runner.make_batch(self.data,self.roots,'next',senses)

    def test_run_resumes_only_matching_input_and_never_reimports(self):
        batch = {'batch_id':'next','senses':[{'headword':'one','part_of_speech':'noun','english_sense':'number'}]}
        path = self.data/'batches'/'next.json'; path.write_text(json.dumps(batch))
        run_dir = self.roots[0]/'batch-runner'/'next'; run_dir.mkdir(parents=True)
        with sqlite3.connect(run_dir/'input.db') as db:
            db.execute('CREATE TABLE meta(key TEXT,value TEXT)')
            db.execute('INSERT INTO meta VALUES (?,?)', ('batch_sha256','wrong'))
            db.execute('CREATE TABLE entries(headword TEXT,sense_index INTEGER,part_of_speech TEXT,english_sense TEXT)')
            db.execute('INSERT INTO entries VALUES (?,?,?,?)',('one',0,'noun','number'))
        with patch('src.batch_runner.generate', side_effect=AssertionError('must not generate')):
            with self.assertRaisesRegex(ValueError,'does not match'):
                batch_runner.run_batch(self.data,self.roots,'next','model')
            (run_dir/'review.db').touch()
            with self.assertRaises(FileExistsError):
                batch_runner.run_batch(self.data,self.roots,'next','model')

    def test_legacy_multi_sense_input_resumes_in_any_sense_order(self):
        senses = [{'headword':'one', 'part_of_speech':'verb', 'english_sense':'z meaning'},
                  {'headword':'one', 'part_of_speech':'noun', 'english_sense':'a meaning'}]
        path = self.data/'batches'/'legacy.json'
        path.write_text(json.dumps({'batch_id':'legacy', 'senses':senses}))
        run_dir = self.roots[0]/'batch-runner'/'legacy'; run_dir.mkdir(parents=True)
        with sqlite3.connect(run_dir/'input.db') as db:
            db.execute('CREATE TABLE meta(key TEXT,value TEXT)')
            db.execute('INSERT INTO meta VALUES (?,?)', ('batch_sha256', hashlib.sha256(path.read_bytes()).hexdigest()))
            db.execute('CREATE TABLE entries(headword TEXT,sense_index INTEGER,part_of_speech TEXT,english_sense TEXT)')
            for index, sense in enumerate(senses):
                db.execute('INSERT INTO entries VALUES (?,?,?,?)', (sense['headword'], index, sense['part_of_speech'], sense['english_sense']))
        with patch('src.batch_runner.generate') as generate, patch('src.batch_runner.import_batch') as importer:
            batch_runner.run_batch(self.data, self.roots, 'legacy', 'model')
        generate.assert_called_once()
        importer.assert_called_once()

    def create_multisense_fixture(self):
        self.patch.stop()
        data = self.root/'full-data'
        copy_baseline(data)
        selection = batch_runner.select(data, self.roots, None, 1)
        batch_id = selection.stem
        word = json.loads(selection.read_text())['headwords'][0]['headword']
        batch = batch_runner.make_batch(data, self.roots, batch_id)
        # Simulate a batch prepared by the earlier per-headword workflow.
        content = json.loads(batch.read_text())
        content.pop('request_mode')
        batch.write_text(json.dumps(content))
        self.assertNotIn('senses', content)
        calls = []
        def fake(command, **kwargs):
            calls.append(command)
            sense = {'part_of_speech':'noun', 'english_sense':'first meaning',
                     'burmese_translation':'\u101b\u1031', 'burmese_sense':'\u101b\u1031', 'usage_note':''}
            response = {'headword':word, 'senses':[sense, {**sense, 'english_sense':'second meaning'}]}
            return SimpleNamespace(returncode=0, stdout=json.dumps({'status':'SUCCESS','response':json.dumps(response)}))
        with patch('src.multisense_run.subprocess.run', side_effect=fake):
            batch_runner.run_batch(data, self.roots, batch_id, 'test-model')
            with self.assertRaises(FileExistsError):
                batch_runner.run_batch(data, self.roots, batch_id, 'test-model')
        self.assertEqual(len(calls), 1)
        records = [json.loads(line) for line in (data/'entries'/f'{batch_id}.jsonl').read_text().splitlines()]
        self.assertEqual([r['response_sense_index'] for r in records], [0, 1])
        self.assertEqual(records[0]['response_envelope_original'], records[1]['response_envelope_original'])
        registry = self.roots[0]/'batch-runner'/batch_id/'registry.db'
        with sqlite3.connect(registry) as db:
            self.assertEqual(db.execute('SELECT processing_status,sense_count FROM batch_headwords WHERE batch_id=?', (batch_id,)).fetchone(), ('generated', 2))
        return data, batch_id, word, records

    def test_multisense_archives_and_builds_with_editorial_changes(self):
        from src.build_dictionary import build
        data, batch_id, word, records = self.create_multisense_fixture()
        build(data, self.root/'dictionary.db')
        with sqlite3.connect(self.root/'dictionary.db') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM entries WHERE headword=?', (word,)).fetchone()[0], 2)
        records[0]['explanation']['burmese_sense'] = '\u1019'
        (data/'entries'/f'{batch_id}.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in records))
        with self.assertRaisesRegex(ValueError, 'editorial review status'):
            build(data, self.root/'bad.db')
        records[0]['explanation']['review_status'] = 'reviewed'
        (data/'entries'/f'{batch_id}.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in records))
        build(data, self.root/'edited.db')

    def test_legacy_senses_and_uncertain_requests_after_multisense(self):
        data, batch_id, word, _ = self.create_multisense_fixture()
        from src.prepare_batch import build as prepare_legacy
        additional = data/'batches'/'additional-sense.json'
        additional.write_text(json.dumps({'batch_id':'additional-sense', 'senses':[{'headword':word, 'part_of_speech':'noun', 'english_sense':'a third meaning'}]}))
        prepare_legacy(additional, data/'candidates'/'ornagai-v2.jsonl', data/'pilot-headwords.json', self.root/'additional.db', self.roots)
        with sqlite3.connect(self.root/'additional.db') as db:
            self.assertEqual(db.execute('SELECT sense_index FROM entries').fetchone(), (2,))
        uncertain = self.roots[0]/'uncertain'; uncertain.mkdir()
        request = next((self.roots[0]/'batch-runner'/batch_id/'responses').glob('*.request.txt'))
        uncertain_request = uncertain/'duplicate.request.txt'
        uncertain_request.write_text(request.read_text())
        with self.assertRaisesRegex(ValueError, 'requested in a local run'):
            prepare_legacy(additional, data/'candidates'/'ornagai-v2.jsonl', data/'pilot-headwords.json', self.root/'blocked.db', self.roots)
        uncertain_request.unlink()
        next_selection = batch_runner.select(data, self.roots, 'legacy-after', 1)
        next_word = json.loads(next_selection.read_text())['headwords'][0]['headword']
        senses_path = self.root/'legacy-senses.json'
        senses_path.write_text(json.dumps([{'headword': next_word, 'part_of_speech':'noun', 'english_sense':'a meaning'}]))
        legacy = batch_runner.make_batch(data, self.roots, 'legacy-after', senses_path)
        prepare_legacy(legacy, data/'candidates'/'ornagai-v2.jsonl', data/'pilot-headwords.json', self.root/'legacy.db', self.roots)

    def test_registry_matches_original_multi_sense_after_edit(self):
        data, batch_id, word, records = self.create_multisense_fixture()
        additional = data/'batches'/'additional-sense.json'
        additional.write_text(json.dumps({'batch_id':'additional-sense', 'senses':[{'headword':word, 'part_of_speech':'noun', 'english_sense':'a third meaning'}]}))
        records[0]['entry']['english_sense'] = 'a third meaning'
        records[0]['entry']['review_status'] = 'reviewed'
        (data/'entries'/f'{batch_id}.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in records))
        original_batch = data/'batches'/'original-sense.json'
        original_batch.write_text(json.dumps({'batch_id':'original-sense', 'senses':[{'headword':word, 'part_of_speech':'noun', 'english_sense':'first meaning'}]}))
        from src.headword_registry import build as build_registry
        build_registry(data, self.root/'edited-registry.db')
        with sqlite3.connect(self.root/'edited-registry.db') as db:
            statuses = dict(db.execute("SELECT batch_id, processing_status FROM batch_senses WHERE batch_id IN ('additional-sense', 'original-sense')"))
            self.assertEqual(statuses, {'additional-sense':'selected', 'original-sense':'generated'})


    def test_multisense_uncertain_request_is_not_retried(self):
        self.patch.stop()
        data = self.root/'full-data'
        copy_baseline(data)
        selection = batch_runner.select(data, self.roots, None, 1)
        batch_id = selection.stem
        batch = batch_runner.make_batch(data, self.roots, batch_id)
        content = json.loads(batch.read_text())
        content.pop('request_mode')
        batch.write_text(json.dumps(content))
        with patch('src.multisense_run.subprocess.run', side_effect=TimeoutError('interrupted')) as fake:
            with self.assertRaises(TimeoutError):
                batch_runner.run_batch(data, self.roots, batch_id, 'test-model')
            with self.assertRaisesRegex(ValueError, 'Uncertain prior request'):
                batch_runner.run_batch(data, self.roots, batch_id, 'test-model')
            self.assertEqual(fake.call_count, 1)

    def test_archive_write_failure_does_not_publish_partial_file(self):
        from src.multisense_run import write_archive
        archive = self.root/'entries.jsonl'
        with self.assertRaises(TypeError):
            write_archive(archive, [{'valid': True}, {'invalid': object()}])
        self.assertFalse(archive.exists())
        self.assertEqual(list(self.root.glob('.archive-*.tmp')), [])
        write_archive(archive, [{'valid': True}])
        with self.assertRaises(FileExistsError):
            write_archive(archive, [{'other': True}])
        self.assertEqual(json.loads(archive.read_text()), {'valid': True})

    def test_batch_id_cannot_escape_paths(self):
        with self.assertRaises(ValueError):
            batch_runner.select(self.data,self.roots,'../bad',1)

    def test_automatic_ids_are_unique_and_sequential(self):
        first = batch_runner.select(self.data,self.roots,None,1)
        second = batch_runner.select(self.data,self.roots,None,1)
        self.assertRegex(first.stem, r'^\d{4}-\d{2}-\d{2}-001$')
        self.assertEqual(second.stem, first.stem[:-3]+'002')

    def test_end_to_end_archives_without_real_gemini(self):
        self.patch.stop()
        data = self.root/'full-data'
        copy_baseline(data)
        selection_path = batch_runner.select(data, self.roots, 'runner-test', 1)
        selected = json.loads(selection_path.read_text())['headwords'][0]['headword']
        senses = self.root/'full-senses.json'
        senses.write_text(json.dumps([{'headword':selected,'part_of_speech':'noun','english_sense':'a test sense'}]))
        batch_runner.make_batch(data, self.roots, 'runner-test', senses)

        def fake_agy(command, **kwargs):
            request = json.loads(command[-1].rsplit('\n\nInput: ', 1)[1])
            result = {**request, 'burmese_translation':'\u101b\u1031',
                      'burmese_sense':'\u101b\u1031', 'usage_note':''}
            return SimpleNamespace(returncode=0, stdout=json.dumps({'status':'SUCCESS','response':json.dumps(result)}))

        with patch('src.generate_senses.subprocess.run', side_effect=fake_agy) as calls:
            batch_runner.run_batch(data, self.roots, 'runner-test', 'test-model')
            self.assertEqual(calls.call_count, 1)
            with self.assertRaises(FileExistsError):
                batch_runner.run_batch(data, self.roots, 'runner-test', 'test-model')
            self.assertEqual(calls.call_count, 1)
        archived = data/'entries'/'runner-test.jsonl'
        self.assertEqual(json.loads(archived.read_text())['entry']['headword'], selected)
        registry = self.roots[0]/'batch-runner'/'runner-test'/'registry.db'
        with sqlite3.connect(registry) as db:
            self.assertEqual(db.execute("SELECT processing_status FROM batch_senses WHERE batch_id='runner-test'").fetchone(), ('generated',))


if __name__ == '__main__':
    unittest.main()
