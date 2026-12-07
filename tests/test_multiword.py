import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from baseline import copy_baseline
from types import SimpleNamespace
from unittest.mock import patch

from src import batch_runner
from src.build_dictionary import build
from src.progress import excluded_headwords, identity, local_requests, pending_batches


class MultiwordTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root/'data'
        copy_baseline(self.data)
        self.roots = [self.root/'runs']
        selection = batch_runner.select(self.data, self.roots, 'array-test', 2)
        self.words = [item['headword'] for item in json.loads(selection.read_text())['headwords']]
        batch_runner.make_batch(self.data, self.roots, 'array-test')

    def response(self, command, **kwargs):
        request = json.loads(command[-1].rsplit('\n\nInput: ', 1)[1])
        self.assertEqual(request['headwords'], self.words)
        self.assertIn('usage_note must always be a string', command[-1])
        sense = {'part_of_speech':'noun', 'english_sense':'a test sense',
                 'burmese_translation':'\u101b\u1031', 'burmese_sense':'\u101b\u1031', 'usage_note':''}
        result = [{'headword':word, 'senses':[sense]} for word in self.words]
        return SimpleNamespace(returncode=0, stdout=json.dumps({'status':'SUCCESS', 'response':json.dumps(result)}))

    def test_one_request_archives_and_builds(self):
        with patch('src.multisense_run.subprocess.run', side_effect=self.response) as call:
            batch_runner.run_batch(self.data, self.roots, 'array-test', 'model')
            self.assertEqual(call.call_count, 1)
        records = [json.loads(line) for line in (self.data/'entries'/'array-test.jsonl').read_text().splitlines()]
        self.assertEqual([r['entry']['headword'] for r in records], self.words)
        self.assertEqual([r['response_headword_index'] for r in records], [0, 1])
        self.assertTrue(all(r['response_envelope_reference'] == 'array-test-batch-envelope.json' for r in records))
        self.assertTrue(all('response_envelope_original' not in r for r in records))
        perf = json.loads((self.data/'runs'/'array-test-batch-performance.json').read_text())
        self.assertEqual((perf['headwords'], perf['senses'], perf['requested_model']), (2, 2, 'model'))
        self.assertGreaterEqual(perf['wall_seconds'], 0)
        with sqlite3.connect(self.roots[0]/'batch-runner'/'array-test'/'registry.db') as db:
            self.assertEqual(db.execute("SELECT count(*) FROM batch_headwords WHERE batch_id='array-test' AND processing_status='generated'").fetchone()[0], 2)
        build(self.data, self.root/'dictionary.db')
        with sqlite3.connect(self.root/'dictionary.db') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM source_provenance WHERE headword IN (?,?)', self.words).fetchone()[0], 2)
            # Both senses share one stored copy of the batch response.
            self.assertEqual(db.execute('SELECT count(*) FROM response_envelopes WHERE envelope_sha256 IN (SELECT envelope_sha256 FROM source_provenance_records WHERE headword IN (?,?))', self.words).fetchone()[0], 1)
        self.assertTrue(all(identity(word, '', '') in local_requests(self.roots) for word in self.words))
        (self.data/'runs'/'array-test-batch-envelope.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'Envelope checksum mismatch'):
            build(self.data, self.root/'bad.db')

    def test_null_usage_note_is_stored_empty_and_raw_response_kept(self):
        def nulls(command, **kwargs):
            response = self.response(command, **kwargs)
            envelope = json.loads(response.stdout)
            result = json.loads(envelope['response'])
            for item in result:
                item['senses'][0]['usage_note'] = None
            envelope['response'] = json.dumps(result)
            return SimpleNamespace(returncode=0, stdout=json.dumps(envelope))
        with patch('src.multisense_run.subprocess.run', side_effect=nulls):
            batch_runner.run_batch(self.data, self.roots, 'array-test', 'model')
        records = [json.loads(line) for line in (self.data/'entries'/'array-test.jsonl').read_text().splitlines()]
        self.assertTrue(all(r['explanation']['usage_note'] == '' for r in records))
        self.assertTrue(all('"usage_note": null' in r['explanation']['raw_response'] for r in records))
        build(self.data, self.root/'dictionary.db')

    def test_excluded_headword_is_left_out_but_the_rest_is_archived(self):
        bad, good = self.words[1], self.words[0]
        def one_bad(command, **kwargs):
            response = self.response(command, **kwargs)
            envelope = json.loads(response.stdout)
            result = json.loads(envelope['response'])
            result[1]['senses'][0].update(english_sense=None, burmese_translation=None, burmese_sense=None, usage_note='Likely a typo.')
            envelope['response'] = json.dumps(result)
            return SimpleNamespace(returncode=0, stdout=json.dumps(envelope))
        with patch('src.multisense_run.subprocess.run', side_effect=one_bad) as call:
            with self.assertRaisesRegex(ValueError, 'english_sense'):
                batch_runner.run_batch(self.data, self.roots, 'array-test', 'model')
            (self.data/'excluded-headwords.json').write_text(json.dumps(
                [{'headword': bad, 'batch_id': 'array-test', 'reason': 'Model flagged a likely typo'}]))
            batch_runner.run_batch(self.data, self.roots, 'array-test', 'model')
            self.assertEqual(call.call_count, 1)
        records = [json.loads(line) for line in (self.data/'entries'/'array-test.jsonl').read_text().splitlines()]
        self.assertEqual([r['entry']['headword'] for r in records], [good])
        self.assertEqual(records[0]['response_headword_index'], 0)
        perf = json.loads((self.data/'runs'/'array-test-batch-performance.json').read_text())
        self.assertEqual((perf['headwords'], perf['excluded_headwords'], perf['senses']), (2, 1, 1))
        with sqlite3.connect(self.roots[0]/'batch-runner'/'array-test'/'registry.db') as db:
            self.assertEqual(dict(db.execute("SELECT headword, processing_status FROM batch_headwords")), {good: 'generated', bad: 'excluded'})
        build(self.data, self.root/'dictionary.db')
        self.assertEqual(excluded_headwords(self.data, 'array-test'), {identity(bad, '', '')[0]})
        self.assertEqual(excluded_headwords(self.data, 'other'), set())
        self.assertNotIn(identity(bad, '', '')[0], {k[0] for k in pending_batches(self.data)})
        self.assertNotIn(bad, [r['headword'] for r in batch_runner.progress(self.data, self.roots)['eligible']])

    def test_uncertain_batch_never_retries(self):
        with patch('src.multisense_run.subprocess.run', side_effect=TimeoutError('interrupted')) as call:
            with self.assertRaises(TimeoutError):
                batch_runner.run_batch(self.data, self.roots, 'array-test', 'model')
            with self.assertRaisesRegex(ValueError, 'Uncertain prior request'):
                batch_runner.run_batch(self.data, self.roots, 'array-test', 'model')
            self.assertEqual(call.call_count, 1)
        self.assertTrue(all(identity(word, '', '') in local_requests(self.roots) for word in self.words))

    def test_incomplete_response_is_not_archived_or_retried(self):
        def incomplete(command, **kwargs):
            response = self.response(command, **kwargs)
            envelope = json.loads(response.stdout)
            envelope['response'] = json.dumps(json.loads(envelope['response'])[:1])
            return SimpleNamespace(returncode=0, stdout=json.dumps(envelope))
        with patch('src.multisense_run.subprocess.run', side_effect=incomplete) as call:
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, 'every headword'):
                    batch_runner.run_batch(self.data, self.roots, 'array-test', 'model')
            self.assertEqual(call.call_count, 1)
        self.assertFalse((self.data/'entries'/'array-test.jsonl').exists())


if __name__ == '__main__':
    unittest.main()
