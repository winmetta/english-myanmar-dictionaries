"""Create a local, generation-ready SQLite input from a reviewed batch draft."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3
from pathlib import Path
from urllib.parse import quote
from src.headword_sources import resolve
from src.progress import archived, check_conflicts, fields, local_requests, pending_batches


def load_batch(batch_path, candidates_path, pilot_path, run_roots=None):
    def validate_senses(senses, wiktionary, existing, batch_id):
        seen = set()
        if not isinstance(senses, list) or not senses:
            raise ValueError('Batch must contain senses')
        for sense in senses:
            if any(not isinstance(sense.get(k), str) or not sense[k].strip() for k in ('headword', 'part_of_speech', 'english_sense')):
                raise ValueError('Every sense needs a headword, part of speech and English sense')
            word = sense['headword']
            identity = fields(sense)
            if identity in seen or (identity in existing and existing[identity][0] != batch_id):
                raise ValueError(f'Duplicate or existing sense: {word}')
            if word not in wiktionary:
                raise ValueError(f'Headword is not an exact Wiktionary match: {word}')
            seen.add(identity)

    batch = json.loads(Path(batch_path).read_text(encoding='utf-8'))
    data = Path(pilot_path).parent
    digest = hashlib.sha256(Path(batch_path).read_bytes()).hexdigest()
    saved = archived(data)
    new_senses = [sense for sense in batch['senses'] if saved.get(fields(sense), (None, None))[1] != batch['batch_id']]
    check_conflicts(new_senses, [('archived', {key: value[0] for key,value in saved.items()}),
        ('selected in another batch', pending_batches(data, batch['batch_id'], digest)),
        ('requested in a local run', local_requests(run_roots if run_roots is not None else [Path('dist')]))])
    words = {item['headword'] for item in batch['senses']}
    metadata, wiki_metadata, wiktionary, ornagai = resolve(Path(pilot_path).parent, words, candidates_path)
    metadata = dict(metadata, _ornagai_matches=ornagai, _wiktionary_metadata=wiki_metadata)
    existing = {}
    for path in sorted((Path(pilot_path).parent/'entries').glob('*.jsonl')):
        for line in path.read_text(encoding='utf-8').splitlines():
            record = json.loads(line)
            request = json.loads(record['request']['prompt'].rsplit('\n\nInput: ', 1)[1])
            identity = fields(request)
            existing[identity] = (record['request'].get('input_metadata', {}).get('batch_id'), record['entry']['sense_index'])
    validate_senses(batch['senses'], wiktionary, existing, batch['batch_id'])
    return batch, metadata


def build(batch_path, candidates_path, pilot_path, output, run_roots=None):
    batch, source = load_batch(batch_path, candidates_path, pilot_path, run_roots)
    next_index, prior_senses = {}, {}
    for path in sorted((Path(pilot_path).parent/'entries').glob('*.jsonl')):
        for line in path.read_text(encoding='utf-8').splitlines():
            entry = json.loads(line)['entry']
            record = json.loads(line)
            request = json.loads(record['request']['prompt'].rsplit('\n\nInput: ', 1)[1])
            word = entry['headword']
            next_index[word] = max(next_index.get(word, 0), entry['sense_index'] + 1)
            prior_senses[fields(request)] = entry['sense_index']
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
            if any(sense['headword'] not in source['_ornagai_matches'] for sense in batch['senses']):
                db.execute('INSERT INTO meta VALUES (?,?)',
                    ('wiktionary_headwords_sha256', source['_wiktionary_metadata']['headwords_sha256']))
            for sense in batch['senses']:
                word = sense['headword']
                provenance = {'wiktionary': 'https://en.wiktionary.org/wiki/' + quote(word.replace(' ', '_'), safe=''),
                    'wiktionary_dump_sha256': source['wiktionary_dump_sha256']}
                if word in source['_ornagai_matches']:
                    provenance = {'ornagai': source['source_url'], **provenance,
                        'ornagai_archive_sha256': source['archive_sha256']}
                db.execute('INSERT OR IGNORE INTO headwords VALUES (?,?)', (word, json.dumps(provenance)))
                identity = fields(sense)
                index = prior_senses.get(identity, next_index.get(word, 0))
                db.execute('INSERT INTO entries VALUES (?,?,?,?)', (word, index, sense['part_of_speech'], sense['english_sense']))
                next_index[word] = max(next_index.get(word, 0), index + 1)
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
    parser.add_argument('--run-root', action='append', type=Path,
                        help='Additional directory containing local run files; dist is always checked')
    args = parser.parse_args()
    print(f'Prepared {build(args.batch, args.candidates, args.pilot, args.output, [Path("dist"), *(args.run_root or [])])} senses in {args.output}')


if __name__ == '__main__':
    main()
