"""Build the pilot SQLite dictionary from versioned JSON source records."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote
from src.import_single import validate_response
from src.headword_sources import resolve
from src.progress import excluded_headwords, identity


def validate_identity(record, word_set, ids, number):
    entry, explanation = record['entry'], record['explanation']
    word, index = entry['headword'], entry['sense_index']
    if word not in word_set or record['id'] in ids:
        raise ValueError(f'Missing headword source or duplicate ID on line {number}')
    ids.add(record['id'])
    if record['id'] != f'{word.encode("utf-8").hex()}-{index}':
        raise ValueError(f'Invalid entry ID on line {number}')
    if (explanation['headword'], explanation['sense_index']) != (word, index):
        raise ValueError(f'Mismatched explanation on line {number}')


@lru_cache(maxsize=16)
def _read_text(path, mtime_ns, size):
    return Path(path).read_text(encoding='utf-8')


def read_run_file(path):
    """Read a run file; a batch envelope is shared by every record of its batch."""
    info = Path(path).stat()
    return _read_text(str(path), info.st_mtime_ns, info.st_size)


@lru_cache(maxsize=16)
def _sha256_text(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


@lru_cache(maxsize=16)
def _parse_envelope(text):
    """Parse an envelope and the JSON answer inside it once. Callers must not mutate the result."""
    envelope = json.loads(text)
    answer = envelope.get('response', '').strip()
    if answer.startswith('```json') and answer.endswith('```'):
        answer = answer[7:-3].strip()
    return envelope, json.loads(answer)


def validate_envelope(record, number, data=None):
    explanation = record['explanation']
    reference = record.get('response_envelope_reference')
    if reference is not None:
        if data is None or Path(reference).name != reference:
            raise ValueError(f'Invalid response envelope reference on line {number}')
        envelope_text = read_run_file(Path(data)/'runs'/reference)
    else:
        envelope_text = record['response_envelope_original']
    if _sha256_text(envelope_text) != record['response_envelope_sha256']:
        raise ValueError(f'Envelope checksum mismatch on line {number}')
    raw = explanation['raw_response']
    if hashlib.sha256(raw.encode('utf-8')).hexdigest() != explanation['response_sha256']:
        raise ValueError(f'Response checksum mismatch on line {number}')
    result = json.loads(raw)
    envelope, answer_result = _parse_envelope(envelope_text)
    if reference is not None:
        index = record.get('response_headword_index')
        if not isinstance(index, int) or isinstance(index, bool) or not isinstance(answer_result, list) or not 0 <= index < len(answer_result):
            raise ValueError(f'Invalid headword response index on line {number}')
        requested = json.loads(record['request']['prompt'].rsplit('\n\nInput: ', 1)[1])
        if len(answer_result) != len(requested['headwords']):
            raise ValueError(f'Incomplete batch response on line {number}')
        answer_result = answer_result[index]
    if envelope.get('status') != 'SUCCESS' or answer_result != result:
        raise ValueError(f'Envelope differs from response on line {number}')
    if record['request']['requested_model'] != explanation['model']:
        raise ValueError(f'Requested model differs on line {number}')
    return result


def original_sense(record, result, requested, number):
    entry = record['entry']
    if 'senses' in result:
        from src.multisense import validate
        word = entry['headword'] if 'headwords' in requested else requested['headword']
        if 'headwords' in requested and (record.get('response_headword_index') not in range(len(requested['headwords'])) or requested['headwords'][record['response_headword_index']] != word):
            raise ValueError(f'Request headword differs on line {number}')
        senses = validate(word, result, requested['max_senses'])
        index = record.get('response_sense_index')
        if (not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(senses)
                or index != entry['sense_index']):
            raise ValueError(f'Invalid response sense index on line {number}')
        result = dict(senses[index], headword=word)
        requested = {k: result[k] for k in ('headword', 'part_of_speech', 'english_sense')}
    return result, requested


def validate_editorial(record, result, number):
    entry, explanation = record['entry'], record['explanation']
    prompt = record['request']['prompt']
    try:
        requested = json.loads(prompt.rsplit('\n\nInput: ', 1)[1])
    except (IndexError, json.JSONDecodeError) as error:
        raise ValueError(f'Cannot read original request on line {number}') from error
    result, requested = original_sense(record, result, requested, number)
    validate_response(requested, result)
    if requested['headword'] != entry['headword']:
        raise ValueError(f'Request headword differs on line {number}')
    if not isinstance(entry['review_status'], str) or not entry['review_status'].strip():
        raise ValueError(f'Missing entry review status on line {number}')
    if (requested['part_of_speech'], requested['english_sense']) != (entry['part_of_speech'], entry['english_sense']) and entry['review_status'] == 'unreviewed':
        raise ValueError(f'Edited English sense needs an editorial review status on line {number}')
    original = (result['burmese_sense'], result['burmese_translation'], result['usage_note'])
    current = (explanation['burmese_sense'], explanation['suggested_translation'], explanation['usage_note'])
    status = explanation['review_status']
    edited = dict(result, burmese_sense=current[0], burmese_translation=current[1], usage_note=current[2])
    validate_response(requested,edited)
    if not isinstance(status, str) or not status.strip():
        raise ValueError(f'Missing explanation review status on line {number}')
    if current != original and status == 'unreviewed':
        raise ValueError(f'Edited explanation needs an editorial review status on line {number}')


def validate_multisense_batch(record, original_batch, source, number):
    if 'headwords' in original_batch and 'senses' not in original_batch:
        if record['entry']['headword'] not in {item['headword'] for item in original_batch['headwords']}:
            raise ValueError(f'Record headword absent from batch on line {number}')
        request_input = json.loads(record['request']['prompt'].rsplit('\n\nInput: ', 1)[1])
        if 'headwords' in request_input and request_input['headwords'] != [item['headword'] for item in original_batch['headwords']]:
            raise ValueError(f'Request headwords differ from batch on line {number}')
        if request_input.get('max_senses') != original_batch['max_senses'] or record['request']['source_sha256'] != source['batch_sha256']:
            raise ValueError(f'Request differs from original batch on line {number}')


@lru_cache(maxsize=8)
def _batches_by_hash(directory, signature):
    found = {}
    for path in sorted(Path(directory, 'batches').glob('*.json')):
        raw = path.read_bytes()
        found.setdefault(hashlib.sha256(raw).hexdigest(), []).append(json.loads(raw))
    return found


def batches_by_hash(directory):
    """Parsed batch files keyed by file checksum; rebuilt when any batch file changes."""
    paths = sorted(Path(directory, 'batches').glob('*.json'))
    signature = tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in paths)
    return _batches_by_hash(str(directory), signature)


def validate_batch_source(record, directory, candidate_metadata, wiki_metadata, number):
    source = record['request'].get('input_metadata')
    if source and 'batch_id' in source:
        matches = batches_by_hash(directory).get(source['batch_sha256'], [])
        if len(matches) != 1 or matches[0]['batch_id'] != source['batch_id']:
            raise ValueError(f'Original batch metadata mismatch on line {number}')
        original_batch = matches[0]
        validate_multisense_batch(record, original_batch, source, number)
        if (source['wiktionary_dump_sha256'], source['ornagai_archive_sha256']) != (candidate_metadata['wiktionary_dump_sha256'], candidate_metadata['archive_sha256']):
            raise ValueError(f'Original source snapshots differ on line {number}')
        if 'wiktionary_headwords_sha256' in source and source['wiktionary_headwords_sha256'] != wiki_metadata['headwords_sha256']:
            raise ValueError(f'Original Wiktionary headword snapshot differs on line {number}')


def validate_batch_coverage(grouped, batches, files, directory=None):
    archived_ids = {batch_id for _, batch_id in grouped} | {path.stem for path in files}
    for batch in batches:
        if 'headwords' not in batch or 'senses' in batch or batch['batch_id'] not in archived_ids:
            continue
        skipped = excluded_headwords(directory, batch['batch_id']) if directory else set()
        expected = {item['headword'] for item in batch['headwords'] if identity(item['headword'], '', '')[0] not in skipped}
        actual = {word for word, batch_id in grouped if batch_id == batch['batch_id']}
        if actual != expected:
            raise ValueError(f"Incomplete archived headwords for batch {batch['batch_id']}")



def validate_groups(records, batches, files, directory=None):
    grouped = {}
    for record in records:
        if 'response_sense_index' in record:
            key = (record['entry']['headword'], record['request']['input_metadata']['batch_id'])
            group = grouped.setdefault(key, [])
            group.append(record)
    for group in grouped.values():
        original = group[0]['explanation']['raw_response']
        if any(r['explanation']['raw_response'] != original or r.get('response_envelope_original') != group[0].get('response_envelope_original') or r.get('response_envelope_reference') != group[0].get('response_envelope_reference') or r['request'] != group[0]['request'] for r in group):
            raise ValueError('Inconsistent records for headword response')
        if sorted(r['response_sense_index'] for r in group) != list(range(len(json.loads(original)['senses']))):
            raise ValueError('Incomplete headword response records')
    validate_batch_coverage(grouped, batches, files, directory)


def add_batch_sources(directory, batches, headwords, word_set):
    batch_words = {sense['headword'] for batch in batches for sense in batch.get('senses', batch.get('headwords', []))}
    candidate_metadata, wiki_metadata, wiktionary, ornagai = resolve(directory, batch_words)
    for batch in batches:
        for sense in batch.get('senses', batch.get('headwords', [])):
            word = sense['headword']
            if word not in word_set:
                if word not in wiktionary:
                    raise ValueError(f'Batch headword lacks exact source match: {word}')
                provenance = {'headword': word, 'batch_id': batch['batch_id'],
                    'url': 'https://en.wiktionary.org/wiki/' + quote(word.replace(' ', '_'), safe=''),
                    'wiktionary_dump_sha256': candidate_metadata['wiktionary_dump_sha256']}
                if word in ornagai:
                    provenance.update(ornagai_url=candidate_metadata['source_url'],
                        ornagai_archive_sha256=candidate_metadata['archive_sha256'])
                headwords.append(provenance)
                word_set.add(word)
    return candidate_metadata, wiki_metadata


def load_records(directory):
    directory = Path(directory)
    metadata = json.loads((directory/'source-metadata.json').read_text(encoding='utf-8'))
    if metadata.get('format') != 'english-myanmar-source-v1':
        raise ValueError('Unsupported source format')
    headwords = json.loads((directory/'pilot-headwords.json').read_text(encoding='utf-8'))['headwords']
    word_set = {item['headword'] for item in headwords}
    if len(word_set) != len(headwords):
        raise ValueError('Duplicate source headwords')
    batches = [json.loads(path.read_text(encoding='utf-8'))
               for path in sorted((directory/'batches').glob('*.json'))]
    candidate_metadata, wiki_metadata = add_batch_sources(directory, batches, headwords, word_set)
    initial = (directory/'runs'/'pilot-response.json').read_bytes()
    if hashlib.sha256(initial).hexdigest() != metadata['metadata']['response_sha256']:
        raise ValueError('Original pilot response checksum mismatch')
    files = sorted((directory/'entries').glob('*.jsonl'))
    if not files:
        raise ValueError('No entry source files')
    records, ids = [], set()
    lines = (line for path in files for line in path.read_text(encoding='utf-8').splitlines())
    for number, line in enumerate(lines,1):
        record = json.loads(line)
        validate_batch_source(record, directory, candidate_metadata, wiki_metadata, number)
        validate_identity(record, word_set, ids, number)
        result = validate_envelope(record, number, directory)
        validate_editorial(record, result, number)
        records.append(record)
    validate_groups(records, batches, files, directory)
    return metadata, headwords, records



def source_digest(directory):
    directory = Path(directory)
    files = [directory/'source-metadata.json', directory/'pilot-headwords.json',
             directory/'pilot-prompt.txt', directory/'runs'/'pilot-response.json',
             directory/'runs'/'pilot-agy-generated-envelope.json']
    files.extend(sorted((directory/'entries').glob('*.jsonl')))
    files.extend(path for path in sorted((directory/'runs').glob('*-batch-envelope.json')))
    files.extend(sorted((directory/'batches').glob('*.json')))
    files.extend(path for path in [directory/'excluded-headwords.json'] if path.exists())
    files.extend(sorted((directory/'candidates').glob('*.jsonl')))
    files.extend(sorted((directory/'candidates').glob('*.metadata.json')))
    files.extend(sorted((directory/'candidates').glob('*.jsonl.gz')))
    digest = hashlib.sha256()
    for path in sorted(files):
        name = path.relative_to(directory).as_posix().encode('utf-8')
        digest.update(name + b'\0' + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def build(directory, output):
    metadata, headwords, records = load_records(directory)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb'):
        pass
    try:
        with closing(sqlite3.connect(output)) as db, db:
            db.executescript('''CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE headwords (headword TEXT PRIMARY KEY, source_json TEXT NOT NULL);
            CREATE TABLE entries (headword TEXT NOT NULL, sense_index INTEGER NOT NULL,
              part_of_speech TEXT NOT NULL, english_sense TEXT NOT NULL, burmese_translation TEXT,
              original_translation TEXT, review_status TEXT NOT NULL, original_english_sense TEXT,
              usage_note TEXT, PRIMARY KEY(headword,sense_index));
            CREATE TABLE response_envelopes (envelope_sha256 TEXT PRIMARY KEY, envelope_text TEXT NOT NULL);
            CREATE TABLE source_provenance_records (headword TEXT NOT NULL, sense_index INTEGER NOT NULL,
              request_json TEXT NOT NULL, envelope_sha256 TEXT NOT NULL REFERENCES response_envelopes(envelope_sha256),
              PRIMARY KEY(headword,sense_index), FOREIGN KEY(headword,sense_index) REFERENCES entries(headword,sense_index));
            CREATE VIEW source_provenance AS
              SELECT p.headword, p.sense_index, p.request_json, r.envelope_text, p.envelope_sha256
              FROM source_provenance_records p JOIN response_envelopes r USING(envelope_sha256);
            CREATE TABLE sense_explanations (headword TEXT NOT NULL, sense_index INTEGER NOT NULL,
              burmese_sense TEXT, suggested_translation TEXT, usage_note TEXT NOT NULL,
              response_sha256 TEXT NOT NULL, raw_response TEXT NOT NULL, model TEXT NOT NULL,
              review_status TEXT NOT NULL, PRIMARY KEY(headword,sense_index),
              FOREIGN KEY(headword,sense_index) REFERENCES entries(headword,sense_index));''')
            db.execute('PRAGMA foreign_keys=ON')
            db.executemany('INSERT INTO meta VALUES (?,?)',metadata['metadata'].items())
            db.executemany('INSERT INTO meta VALUES (?,?)', [('source_records_sha256',source_digest(directory)),('source_records_format','english-myanmar-source-v1')])
            db.executemany('INSERT INTO headwords VALUES (?,?)',[(item['headword'],json.dumps(item,ensure_ascii=False)) for item in headwords])
            for item in records:
                e, x = item['entry'], item['explanation']
                db.execute('INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?)',tuple(e[k] for k in ('headword','sense_index','part_of_speech','english_sense','burmese_translation','original_translation','review_status','original_english_sense','usage_note')))
                envelope_text = read_run_file(directory/'runs'/item['response_envelope_reference']) if 'response_envelope_reference' in item else item['response_envelope_original']
                # A batch response is shared by every sense in the batch: store it once.
                db.execute('INSERT OR IGNORE INTO response_envelopes VALUES (?,?)', (item['response_envelope_sha256'], envelope_text))
                db.execute('INSERT INTO source_provenance_records VALUES (?,?,?,?)', (e['headword'],e['sense_index'],json.dumps(item['request'],ensure_ascii=False),item['response_envelope_sha256']))
                db.execute('INSERT INTO sense_explanations VALUES (?,?,?,?,?,?,?,?,?)',tuple(x[k] for k in ('headword','sense_index','burmese_sense','suggested_translation','usage_note','response_sha256','raw_response','model','review_status')))
            if db.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('Source contains unmatched explanations')
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return len(records)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data',type=Path,default=Path('data'))
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    print(f'Built {build(a.data,a.output)} senses in {a.output}')

if __name__ == '__main__': main()
