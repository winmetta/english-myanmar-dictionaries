"""Prepare a small, source-attributed Wiktionary headword pilot."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3
from pathlib import Path

WORDS = ('water', 'hello', 'love', 'help', 'food', 'eat', 'drink', 'go', 'come',
         'house', 'mother', 'father', 'friend', 'good', 'bad', 'day', 'night',
         'book', 'work', 'money', 'bank', 'run', 'time', 'name', 'school',
         'thank', 'please', 'yes', 'no', 'where')


def prepare(source, output):
    source = Path(source).resolve()
    with source.open('rb') as f:
        checksum = hashlib.file_digest(f, 'sha256').hexdigest()
    uri = source.as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        meta = dict(db.execute('SELECT key, value FROM meta'))
        records = []
        for word in WORDS:
            rows = list(db.execute('SELECT DISTINCT headword, part_of_speech, entry_url FROM entries WHERE headword_key = ? ORDER BY headword, part_of_speech', (word,)))
            if rows:
                records.append({'headword': word, 'entries': [{'headword': h, 'pos': pos, 'url': url} for h, pos, url in rows]})
    result = {'source': 'English Wiktionary via Wiktextract / Kaikki', 'source_url': meta['source_url'],
              'dump_date': meta['dump_date'], 'dump_sha256': meta['input_sha256'],
              'extract_sha256': checksum, 'selection': 'hand-picked everyday and ambiguous headwords present in the Burmese-translation extract; not a frequency ranking',
              'headwords': records}
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write('\n')
    return len(records)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--wiktionary-db', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    print(f'Prepared {prepare(a.wiktionary_db, a.output)} headwords')

if __name__ == '__main__':
    main()
