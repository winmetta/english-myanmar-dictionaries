import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from baseline import copy_baseline

from src.import_single import import_batch
from src.prepare_batch import build
from src.prompt import make_prompt
from src.run_manifest import initialize_manifest


class BatchArchiveWorkflowTests(unittest.TestCase):
    def test_import_archives_and_updates_registry(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / 'data'
            copy_baseline(data)
            sense = {'headword': 'apple', 'part_of_speech': 'noun',
                     'english_sense': 'a round fruit used in a test'}
            batch = data / 'batches' / 'archive-test.json'
            batch.write_text(json.dumps({'batch_id': 'archive-test', 'senses': [sense]}))
            source = root / 'source.db'
            build(batch, data / 'candidates' / 'ornagai-v2.jsonl', data / 'pilot-headwords.json', source)
            with closing(sqlite3.connect(source)) as db:
                index = db.execute('SELECT sense_index FROM entries').fetchone()[0]
            responses = root / 'responses'
            responses.mkdir()
            initialize_manifest(source, responses, 'test-model')
            stem = f"{sense['headword'].encode().hex()}-{index}"
            result = {**sense, 'burmese_translation': '\u101b\u1031',
                      'burmese_sense': '\u101b\u1031', 'usage_note': ''}
            answer = json.dumps(result, ensure_ascii=False)
            (responses / f'{stem}.json').write_text(answer, encoding='utf-8')
            (responses / f'{stem}.envelope.json').write_text(
                json.dumps({'status': 'SUCCESS', 'response': answer}, ensure_ascii=False), encoding='utf-8')
            (responses / f'{stem}.request.txt').write_text(
                'Answer directly with JSON. Do not use tools, create plans, read or change files. '
                + make_prompt(*sense.values()), encoding='utf-8')
            archive, review, registry = data / 'entries' / 'archive-test.jsonl', root / 'review.db', root / 'registry.db'
            import_batch(source, responses, 'test-model', (review, archive, registry), data)
            self.assertEqual(json.loads(archive.read_text())['explanation']['raw_response'], answer)
            with closing(sqlite3.connect(registry)) as db:
                self.assertEqual(db.execute("SELECT processing_status FROM batch_senses WHERE batch_id='archive-test'").fetchone()[0], 'generated')


if __name__ == '__main__':
    unittest.main()
