import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from baseline import copy_baseline
from src.build_dictionary import build, validate_groups


class BuildDictionaryTests(unittest.TestCase):
    def test_source_build_matches_pilot(self):
        with tempfile.TemporaryDirectory() as d:
            result=Path(d)/'pilot.db'; data=Path(d)/'data'; copy_baseline(data)
            self.assertEqual(build(data,result),83)
            with closing(sqlite3.connect(result)) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                self.assertEqual(db.execute('SELECT count(*) FROM headwords').fetchone()[0],60)
                self.assertEqual(db.execute('SELECT count(*) FROM source_provenance').fetchone()[0],83)
                self.assertIn('reconstructed',db.execute("SELECT request_json FROM source_provenance WHERE headword='bad'").fetchone()[0])
                self.assertIn('captured verbatim',db.execute("SELECT request_json FROM source_provenance WHERE headword='apple'").fetchone()[0])
                self.assertEqual(db.execute("SELECT count(*) FROM sense_explanations WHERE review_status='unreviewed'").fetchone()[0],83)
            with self.assertRaises(FileExistsError): build(data,result)

    def test_editorial_correction_keeps_original_response(self):
        with tempfile.TemporaryDirectory() as d:
            data=Path(d)/'data';copy_baseline(data)
            path=data/'entries'/'pilot.jsonl';lines=path.read_text(encoding='utf-8').splitlines()
            item=json.loads(lines[0]); original=item['explanation']['raw_response']
            item['explanation']['burmese_sense']='ပြင်ဆင်ထားသော အဓိပ္ပာယ်'
            item['explanation']['review_status']='editorial_draft_needs_native_review'
            item['entry']['english_sense']='corrected English sense'
            item['entry']['part_of_speech']='corrected part of speech'
            item['entry']['review_status']='editorial_draft_needs_native_review'
            lines[0]=json.dumps(item,ensure_ascii=False);path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
            output=Path(d)/'edited.db';build(data,output)
            with closing(sqlite3.connect(output)) as db:
                row=db.execute('SELECT burmese_sense,raw_response,review_status FROM sense_explanations WHERE headword=? AND sense_index=?',(item['entry']['headword'],item['entry']['sense_index'])).fetchone()
                self.assertEqual(row,('ပြင်ဆင်ထားသော အဓိပ္ပာယ်',original,'editorial_draft_needs_native_review'))
            item['entry']['review_status']='   '
            lines[0]=json.dumps(item,ensure_ascii=False);path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'Missing entry review status'): build(data,Path(d)/'missing-status.db')
            item['entry']['review_status']='editorial_draft_needs_native_review'
            item['explanation']['review_status']='unreviewed'
            lines[0]=json.dumps(item,ensure_ascii=False);path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'editorial review status'): build(data,Path(d)/'invalid.db')

    def test_missing_archived_headword_is_rejected_but_pending_batch_is_allowed(self):
        batch = {'batch_id':'sample', 'headwords':[{'headword':'one'}, {'headword':'two'}]}
        record = {'entry':{'headword':'one'}, 'request':{'input_metadata':{'batch_id':'sample'}},
                  'explanation':{'raw_response':json.dumps({'senses':[{}]})},
                  'response_sense_index':0, 'response_envelope_original':'envelope'}
        with self.assertRaisesRegex(ValueError, 'Incomplete archived headwords'):
            validate_groups([record], [batch], [Path('sample.jsonl')])
        with self.assertRaisesRegex(ValueError, 'Incomplete archived headwords'):
            validate_groups([], [batch], [Path('sample.jsonl')])
        validate_groups([], [batch], [])

    def test_tampered_response_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            data=Path(d)/'data';copy_baseline(data)
            path=data/'entries'/'pilot.jsonl';lines=path.read_text(encoding='utf-8').splitlines()
            item=json.loads(lines[0]);item['explanation']['raw_response']+=' '
            lines[0]=json.dumps(item,ensure_ascii=False);path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'checksum mismatch'): build(data,Path(d)/'invalid.db')

if __name__ == '__main__': unittest.main()
