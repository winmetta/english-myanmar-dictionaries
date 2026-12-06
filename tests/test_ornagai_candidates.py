import gzip
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from src.ornagai_candidates import build


class OrnagaiCandidatesTests(unittest.TestCase):
    def test_comparison_preserves_candidates_without_definitions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive, database, dump, output = (root / name for name in ('source.zip', 'review.db', 'wiki.gz', 'result.jsonl'))
            archive.write_bytes(b'source archive')
            checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
            with closing(sqlite3.connect(database)) as db, db:
                db.executescript('CREATE TABLE sources (id TEXT, input_sha256 TEXT); CREATE TABLE entries (source_id TEXT, headword TEXT, definition TEXT);')
                db.execute('INSERT INTO sources VALUES (?,?)', ('ornagai', checksum))
                db.executemany('INSERT INTO entries VALUES (?,?,?)', [('ornagai', 'Water', 'private'), ('ornagai', 'missing', 'private'), ('other', 'other', 'private')])
            with gzip.open(dump, 'wt', encoding='utf-8') as stream:
                for item in [{'word': 'water', 'lang_code': 'en'}, {'word': 'missing', 'lang_code': 'fr'}]:
                    stream.write(json.dumps(item) + '\n')
            self.assertEqual(build(database, archive, dump, '2026-10-01', output), (2, 0, 1))
            text = output.read_text(encoding='utf-8')
            # The tracked header defines the original JSONL serialization order.
            tracked_header = Path('data/candidates/ornagai-v2.jsonl').open(encoding='utf-8')
            with tracked_header:
                metadata = json.loads(next(tracked_header))['metadata']
            metadata['archive_sha256'] = checksum
            metadata['wiktionary_dump_date'] = '2026-10-01'
            metadata['wiktionary_dump_sha256'] = hashlib.sha256(dump.read_bytes()).hexdigest()
            expected = json.dumps({'metadata': metadata}, ensure_ascii=False) + '\n'
            expected += json.dumps({'headword':'Water', 'wiktionary_exact':False, 'wiktionary_casefold':True}, ensure_ascii=False) + '\n'
            expected += json.dumps({'headword':'missing', 'wiktionary_exact':False, 'wiktionary_casefold':False}, ensure_ascii=False) + '\n'
            self.assertEqual(output.read_bytes(), expected.encode('utf-8'))
            self.assertNotIn('private', text)
            rows = [json.loads(line) for line in text.splitlines()]
            self.assertEqual(rows[1], {'headword': 'Water', 'wiktionary_exact': False, 'wiktionary_casefold': True})
            with self.assertRaises(FileExistsError):
                build(database, archive, dump, '2026-10-01', output)
            archive.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                build(database, archive, dump, '2026-10-01', root / 'other.jsonl')


if __name__ == '__main__':
    unittest.main()
