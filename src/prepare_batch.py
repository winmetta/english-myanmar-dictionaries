"""Create a local, generation-ready SQLite input from a reviewed batch draft."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3
from pathlib import Path
from urllib.parse import quote


def load_batch(batch_path, candidates_path, pilot_path):
    def validate_senses(senses, candidates, existing):
        seen = set()
        if not isinstance(senses, list) or not senses:
            raise ValueError('Batch must contain senses')
        for sense in senses:
            if any(not isinstance(sense.get(k), str) or not sense[k].strip() for k in ('headword', 'part_of_speech', 'english_sense')):
                raise ValueError('Every sense needs a headword, part of speech and English sense')
            word = sense['headword']
            if word.casefold() in seen or word.casefold() in existing:
                raise ValueError(f'Duplicate or existing pilot headword: {word}')
            if not candidates.get(word, {}).get('wiktionary_exact'):
                raise ValueError(f'Candidate is not an exact Ornagai and Wiktionary match: {word}')
            seen.add(word.casefold())

    batch = json.loads(Path(batch_path).read_text(encoding='utf-8'))
    lines = Path(candidates_path).read_text(encoding='utf-8').splitlines()
    metadata = json.loads(lines[0])['metadata']
    candidates = {item['headword']: item for item in map(json.loads, lines[1:])}
    pilot = json.loads(Path(pilot_path).read_text(encoding='utf-8'))
    existing = {item['headword'].casefold() for item in pilot['headwords']}
    validate_senses(batch['senses'], candidates, existing)
    return batch, metadata


def build(batch_path, candidates_path, pilot_path, output):
    batch, source = load_batch(batch_path, candidates_path, pilot_path)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb'):
        pass
    try:
        with closing(sqlite3.connect(output)) as db, db:
            db.executescript('''CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE headwords (headword TEXT PRIMARY KEY, source_json TEXT NOT NULL);
                CREATE TABLE entries (headword TEXT NOT NULL, sense_index INTEGER NOT NULL,
                    part_of_speech TEXT NOT NULL, english_sense TEXT NOT NULL,
                    PRIMARY KEY (headword, sense_index));''')
            checksum = hashlib.sha256(Path(batch_path).read_bytes()).hexdigest()
            db.executemany('INSERT INTO meta VALUES (?,?)', [('batch_id', batch['batch_id']),
                ('batch_sha256', checksum), ('requested_english_variety', 'en-US; model output not independently verified'),
                ('wiktionary_dump_sha256', source['wiktionary_dump_sha256']),
                ('ornagai_archive_sha256', source['archive_sha256'])])
            for sense in batch['senses']:
                word = sense['headword']
                provenance = {'ornagai': source['source_url'],
                    'wiktionary': 'https://en.wiktionary.org/wiki/' + quote(word.replace(' ', '_'), safe=''),
                    'wiktionary_dump_sha256': source['wiktionary_dump_sha256'],
                    'ornagai_archive_sha256': source['archive_sha256']}
                db.execute('INSERT INTO headwords VALUES (?,?)', (word, json.dumps(provenance)))
                db.execute('INSERT INTO entries VALUES (?,?,?,?)', (word, 0, sense['part_of_speech'], sense['english_sense']))
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return len(batch['senses'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch', type=Path, required=True)
    parser.add_argument('--candidates', type=Path, default=Path('data/candidates/ornagai-v2.jsonl'))
    parser.add_argument('--pilot', type=Path, default=Path('data/pilot-headwords.json'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(f'Prepared {build(args.batch, args.candidates, args.pilot, args.output)} senses in {args.output}')


if __name__ == '__main__':
    main()
