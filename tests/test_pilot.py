import json
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.import_response import build, validate
from src.prompt import make_prompt
from src.revise_pilot import REVISIONS, revise


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.pilot = {'source': 'Wiktionary', 'dump_date': '2026-10-01', 'dump_sha256': 'abc',
                      'headwords': [{'headword': 'water', 'entries': [{'pos': 'noun', 'url': 'source'}]}]}
        self.response = {'entries': [{'headword': 'water', 'senses': [{'part_of_speech': 'noun',
                         'english_sense': 'liquid', 'burmese_translation': 'ရေ'}]}]}

    def test_prompt_excludes_source_definitions(self):
        prompt = make_prompt('water', 'noun', 'a drinkable liquid')
        self.assertIn('water', prompt)
        self.assertNotIn('source', prompt)
        self.assertIn('usage_note', prompt)
        self.assertIn('burmese_sense', prompt)
        self.assertIn('separate from the short Burmese headword translation', prompt)
        self.assertIn('ONLY the specified English meaning', prompt)

    def test_rejects_missing_duplicate_and_non_myanmar(self):
        for response in ({'entries': []}, {'entries': self.response['entries'] * 2},
                         {'entries': [{'headword': 'water', 'senses': [{'part_of_speech': 'noun', 'english_sense': 'liquid', 'burmese_translation': 'water'}]}]}):
            with self.assertRaises(ValueError):
                validate(self.pilot, response)

    def test_revised_copy_preserves_original_values(self):
        original = Path('dist/pilot-draft.db')
        if not original.exists():
            self.skipTest('local pilot database is unavailable')
        with tempfile.TemporaryDirectory() as directory:
            revised = Path(directory) / 'review.db'
            revise(original, revised)
            with closing(sqlite3.connect(original)) as old, closing(sqlite3.connect(revised)) as new:
                original_rows = list(old.execute('SELECT headword,sense_index,english_sense,burmese_translation FROM entries'))
                for word, index, meaning, translation in original_rows:
                    row = new.execute('SELECT original_english_sense,original_translation FROM entries WHERE headword=? AND sense_index=?', (word,index)).fetchone()
                    self.assertEqual(row, (meaning, translation))
                self.assertEqual(new.execute("SELECT count(*) FROM entries WHERE review_status='editorial_draft_needs_native_review'").fetchone()[0], len(REVISIONS))
                self.assertEqual(new.execute("SELECT count(*) FROM entries WHERE review_status='editorial_addition_needs_native_review'").fetchone()[0], 2)

    def test_import_preserves_unreviewed_and_source(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            pilot, response, output = d / 'pilot.json', d / 'response.json', d / 'draft.db'
            pilot.write_text(json.dumps(self.pilot), encoding='utf-8')
            response.write_text(json.dumps(self.response, ensure_ascii=False), encoding='utf-8')
            build(pilot, response, 'test-model', output)
            with closing(sqlite3.connect(output)) as db, db:
                self.assertEqual(db.execute('SELECT headword, review_status FROM entries').fetchone(), ('water', 'unreviewed'))
                self.assertEqual(db.execute("SELECT value FROM meta WHERE key='model'").fetchone()[0], 'test-model')
                self.assertIn('source', db.execute('SELECT source_json FROM headwords').fetchone()[0])
            with self.assertRaises(FileExistsError):
                build(pilot, response, 'test-model', output)


if __name__ == '__main__':
    unittest.main()
