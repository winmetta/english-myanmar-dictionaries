"""Validate a Gemini JSON response and save it as an unreviewed SQLite draft."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3
import unicodedata
from pathlib import Path


def validate(pilot, response):
    expected = {row['headword'] for row in pilot['headwords']}
    if not isinstance(response, dict) or not isinstance(response.get('entries'), list):
        raise ValueError('Response must contain an entries array')
    seen = set()
    for item in response['entries']:
        if not isinstance(item, dict) or item.get('headword') not in expected or item['headword'] in seen:
            raise ValueError('Unexpected or duplicate headword')
        seen.add(item['headword'])
        senses = item.get('senses')
        if not isinstance(senses, list) or len(senses) > 3:
            raise ValueError('Expected at most three senses')
        for sense in senses:
            if not isinstance(sense, dict) or any(not isinstance(sense.get(k), str) or not sense[k].strip() for k in ('part_of_speech', 'english_sense', 'burmese_translation')):
                raise ValueError('Invalid sense fields')
            if not any('\u1000' <= c <= '\u109f' for c in sense['burmese_translation']):
                raise ValueError('Translation has no Myanmar characters')
    if seen != expected:
        raise ValueError('Missing headwords in response')


def build(pilot_path, response_path, model, output):
    pilot = json.loads(Path(pilot_path).read_text(encoding='utf-8'))
    raw = Path(response_path).read_bytes()
    response = json.loads(raw)
    validate(pilot, response)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb'):
        pass
    try:
        with closing(sqlite3.connect(output)) as db, db:
            db.executescript('''CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE entries (headword TEXT NOT NULL, sense_index INTEGER NOT NULL,
                  part_of_speech TEXT NOT NULL, english_sense TEXT NOT NULL,
                  burmese_translation TEXT NOT NULL, original_translation TEXT NOT NULL,
                  review_status TEXT NOT NULL, PRIMARY KEY(headword, sense_index));
                CREATE TABLE headwords (headword TEXT PRIMARY KEY, source_json TEXT NOT NULL);''')
            meta = {'model': model, 'response_sha256': hashlib.sha256(raw).hexdigest(),
                    'pilot_sha256': hashlib.sha256(Path(pilot_path).read_bytes()).hexdigest(),
                    'source': pilot['source'], 'dump_date': pilot['dump_date'],
                    'dump_sha256': pilot['dump_sha256'], 'review_status': 'unreviewed'}
            db.executemany('INSERT INTO meta VALUES (?,?)', meta.items())
            db.executemany('INSERT INTO headwords VALUES (?,?)', [(x['headword'], json.dumps(x, ensure_ascii=False)) for x in pilot['headwords']])
            for item in response['entries']:
                for i, sense in enumerate(item['senses']):
                    text = sense['burmese_translation']
                    db.execute('INSERT INTO entries VALUES (?,?,?,?,?,?,?)', (item['headword'], i, sense['part_of_speech'], sense['english_sense'], unicodedata.normalize('NFC', text), text, 'unreviewed'))
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pilot', type=Path, required=True)
    p.add_argument('--response', type=Path, required=True)
    p.add_argument('--model', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    build(a.pilot, a.response, a.model, a.output)

if __name__ == '__main__':
    main()
