"""Build a local headword and sense registry from versioned source files."""
import argparse
from contextlib import closing
import gzip
import hashlib
import json
import sqlite3
from pathlib import Path
from src.build_dictionary import load_records, source_digest
from src.progress import excluded_headwords, identity


def add_ngsl(db, ngsl_path, ngsl_metadata):
    raw = ngsl_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ngsl_metadata['records_sha256']:
        raise ValueError('NGSL headword checksum mismatch')
    records = [json.loads(line) for line in raw.splitlines()]
    if len(records) != ngsl_metadata['headword_count']:
        raise ValueError('NGSL headword count mismatch')
    for expected, record in enumerate(records, 1):
        word, rank = record['headword'], record['rank']
        if not isinstance(word, str) or not word or rank != expected:
            raise ValueError('Invalid NGSL headword or rank')
        db.execute('INSERT OR IGNORE INTO headwords VALUES (?)', (word,))
        db.execute('INSERT INTO ngsl_ranks VALUES (?,?)', (word, rank))
        db.execute('INSERT INTO headword_sources VALUES (?,?,?,?)',
            (word, 'ngsl', 'exact', ngsl_metadata['source_sha256']))


def add_candidates(db, candidates, metadata):
    for item in candidates:
        word = item['headword']
        db.execute('INSERT OR IGNORE INTO headwords VALUES (?)', (word,))
        db.execute('INSERT INTO headword_sources VALUES (?,?,?,?)',
            (word, 'ornagai', 'exact', metadata['archive_sha256']))
        if item['wiktionary_casefold']:
            kind = 'exact' if item['wiktionary_exact'] else 'casefold'
            db.execute('INSERT INTO headword_sources VALUES (?,?,?,?)',
                (word, 'wiktionary', kind, metadata['wiktionary_dump_sha256']))


def add_pilot(db, data, pilot):
    pilot_snapshot = json.loads((data/'pilot-headwords.json').read_text(encoding='utf-8'))['dump_sha256']
    for item in pilot:
        word = item['headword']
        db.execute('INSERT OR IGNORE INTO headwords VALUES (?)', (word,))
        db.execute('INSERT OR IGNORE INTO headword_sources VALUES (?,?,?,?)',
            (word, 'wiktionary', 'exact', pilot_snapshot))


def add_wiktionary(db, wiktionary_path, wiktionary_metadata, metadata):
    with wiktionary_path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if digest != wiktionary_metadata['headwords_sha256']:
        raise ValueError('Wiktionary headword checksum mismatch')
    if wiktionary_metadata['dump_sha256'] != metadata['wiktionary_dump_sha256']:
        raise ValueError('Wiktionary and Ornagai comparison snapshots differ')
    count = 0
    with gzip.open(wiktionary_path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            word = json.loads(line)
            if not isinstance(word, str) or not word:
                raise ValueError('Invalid Wiktionary headword')
            db.execute('INSERT OR IGNORE INTO headwords VALUES (?)', (word,))
            db.execute('''INSERT INTO headword_sources VALUES (?,?,?,?)
                ON CONFLICT(headword,source) DO UPDATE SET match_type=excluded.match_type,
                snapshot=excluded.snapshot''',
                (word, 'wiktionary', 'exact', wiktionary_metadata['dump_sha256']))
            count += 1
    if count != wiktionary_metadata['headword_count']:
        raise ValueError('Wiktionary headword count mismatch')


def add_records(db, records):
    lookup = {}
    for record in records:
        e, x = record['entry'], record['explanation']
        word, index = e['headword'], e['sense_index']
        request = json.loads(record['request']['prompt'].rsplit('\n\nInput: ', 1)[1])
        response = json.loads(x['raw_response'])
        original = response['senses'][record['response_sense_index']] if 'senses' in response else request
        lookup[(word, original['part_of_speech'], original['english_sense'])] = index
        db.execute('INSERT OR IGNORE INTO headwords VALUES (?)', (word,))
        batch_id = record['request'].get('input_metadata', {}).get('batch_id')
        db.execute('INSERT INTO senses VALUES (?,?,?,?,?,?,?,?)',
            (word, index, e['part_of_speech'], e['english_sense'], 'generated',
             e['review_status'], x['review_status'], batch_id))
    return lookup


def add_batches(db, batches, lookup, data=None):
    for batch in batches:
        batch_id = batch['batch_id']
        skipped = excluded_headwords(data, batch_id) if data else set()
        for item in batch.get('headwords', []):
            word = item['headword']
            db.execute('INSERT OR IGNORE INTO headwords VALUES (?)', (word,))
            count = db.execute('SELECT count(*) FROM senses WHERE headword=? AND batch_id=?', (word, batch_id)).fetchone()[0]
            state = 'generated' if count else 'excluded' if identity(word, '', '')[0] in skipped else 'selected'
            db.execute('INSERT INTO batch_headwords VALUES (?,?,?,?)', (batch_id, word, state, count))
        for sense in batch.get('senses', []):
            word, pos, meaning = (sense[k] for k in ('headword', 'part_of_speech', 'english_sense'))
            db.execute('INSERT OR IGNORE INTO headwords VALUES (?)', (word,))
            index = lookup.get((word, pos, meaning))
            state = 'generated' if index is not None else 'selected'
            db.execute('INSERT INTO batch_senses VALUES (?,?,?,?,?,?)',
                (batch_id, word, pos, meaning, state, index))


def create_schema(db):
    db.executescript('''CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE headwords (headword TEXT PRIMARY KEY);
        CREATE TABLE headword_sources (headword TEXT NOT NULL, source TEXT NOT NULL,
            match_type TEXT NOT NULL, snapshot TEXT NOT NULL,
            PRIMARY KEY(headword, source));
        CREATE TABLE ngsl_ranks (headword TEXT PRIMARY KEY, rank INTEGER NOT NULL UNIQUE);
        CREATE VIEW master_headwords AS
            SELECT h.headword, n.rank AS ngsl_rank
            FROM headwords h LEFT JOIN ngsl_ranks n ON n.headword=h.headword;
        CREATE TABLE senses (headword TEXT NOT NULL, sense_index INTEGER NOT NULL,
            part_of_speech TEXT NOT NULL, english_sense TEXT NOT NULL,
            processing_status TEXT NOT NULL, entry_review_status TEXT NOT NULL,
            explanation_review_status TEXT NOT NULL, batch_id TEXT,
            PRIMARY KEY(headword, sense_index));
        CREATE TABLE batch_headwords (batch_id TEXT NOT NULL, headword TEXT NOT NULL,
            processing_status TEXT NOT NULL, sense_count INTEGER NOT NULL, PRIMARY KEY(batch_id,headword));
        CREATE TABLE batch_senses (batch_id TEXT NOT NULL, headword TEXT NOT NULL,
            part_of_speech TEXT NOT NULL, english_sense TEXT NOT NULL,
            processing_status TEXT NOT NULL, sense_index INTEGER,
            PRIMARY KEY(batch_id, headword, part_of_speech, english_sense));''')


def build(data, output):

    data, output = Path(data), Path(output)
    _, pilot, records = load_records(data)
    candidates_path = data / 'candidates' / 'ornagai-v2.jsonl'
    with candidates_path.open(encoding='utf-8') as stream:
        metadata = json.loads(next(stream))['metadata']
        candidates = [json.loads(line) for line in stream]
    batches = [json.loads(path.read_text(encoding='utf-8')) for path in sorted((data/'batches').glob('*.json'))]
    wiktionary_path = data/'candidates'/'wiktionary-en-2026-10-01.jsonl.gz'
    wiktionary_metadata = json.loads((data/'candidates'/'wiktionary-en-2026-10-01.metadata.json').read_text(encoding='utf-8'))
    ngsl_path = data/'candidates'/'ngsl-1.2.jsonl'
    ngsl_metadata = json.loads((data/'candidates'/'ngsl-1.2.metadata.json').read_text(encoding='utf-8'))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb'):
        pass
    try:
        with closing(sqlite3.connect(output)) as db, db:
            create_schema(db)
            db.execute('INSERT INTO meta VALUES (?,?)', ('source_records_sha256', source_digest(data)))
            db.execute('INSERT INTO meta VALUES (?,?)', ('wiktionary_headwords_sha256', wiktionary_metadata['headwords_sha256']))
            add_candidates(db, candidates, metadata)
            add_pilot(db, data, pilot)
            add_wiktionary(db, wiktionary_path, wiktionary_metadata, metadata)
            add_ngsl(db, ngsl_path, ngsl_metadata)
            add_batches(db, batches, add_records(db, records), data)
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path('data'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    build(args.data, args.output)
    print(f'Built registry: {args.output}')


if __name__ == '__main__':
    main()
