"""Find exact sense identities already selected, archived or requested locally."""
import json
import unicodedata
import fcntl
from contextlib import contextmanager
from pathlib import Path


def identity(word, part_of_speech, english_sense):
    def normalize(value):
        return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())
    return tuple(map(normalize, (word, part_of_speech, english_sense)))


def fields(sense):
    return identity(sense['headword'], sense['part_of_speech'], sense['english_sense'])


def excluded_headwords(data, batch_id=None):
    """Headwords deliberately left out, recorded in data/excluded-headwords.json.

    With a batch ID, only exclusions recorded for that batch are returned.
    """
    path = Path(data)/'excluded-headwords.json'
    if not path.exists():
        return set()
    items = json.loads(path.read_text(encoding='utf-8'))
    for item in items:
        if not all(isinstance(item.get(k), str) and item[k].strip() for k in ('headword', 'batch_id', 'reason')):
            raise ValueError('Each exclusion needs a headword, batch_id and reason')
    return {identity(item['headword'], '', '')[0] for item in items if batch_id in (None, item['batch_id'])}


def original_fields(record):
    request = json.loads(record['request']['prompt'].rsplit('\n\nInput: ', 1)[1])
    if 'english_sense' in request:
        return fields(request)
    response = json.loads(record['explanation']['raw_response'])
    sense = response['senses'][record['response_sense_index']]
    return fields(dict(sense, headword=request.get('headword', record['entry']['headword'])))


def archived(data):
    found = {}
    for path in sorted((Path(data)/'entries').glob('*.jsonl')):
        for line in path.read_text(encoding='utf-8').splitlines():
            record = json.loads(line)
            key = original_fields(record)
            found[key] = (path, record['request'].get('input_metadata', {}).get('batch_id'))
    return found


def completed_headword_requests(data):
    from src.build_dictionary import read_run_file, validate_editorial, validate_envelope
    groups = {}
    for path in sorted((Path(data)/'entries').glob('*.jsonl')):
        for line in path.read_text(encoding='utf-8').splitlines():
            record = json.loads(line)
            if 'response_sense_index' not in record:
                continue
            validate_editorial(record, validate_envelope(record, 0, data), 0)
            request = record['request']
            key = (request['input_metadata']['batch_id'], request['prompt'], record['explanation']['raw_response'], record.get('response_envelope_original') if 'response_envelope_reference' not in record else read_run_file(Path(data)/'runs'/record['response_envelope_reference']))
            groups.setdefault(key, []).append(record['response_sense_index'])
    by_request = {}
    for (batch_id, prompt, raw, envelope), indexes in groups.items():
        response = json.loads(raw)
        if indexes and sorted(indexes) == list(range(len(response['senses']))):
            by_request.setdefault((batch_id, prompt, envelope), set()).add(response['headword'])
    def keys(words):
        return {identity(word, '', '')[0] for word in words}
    completed = {key for key, words in by_request.items()
                 if keys(words) == keys(request_headwords(key[1])) - excluded_headwords(data, key[0])}
    return completed


def request_headwords(prompt):
    request = json.loads(prompt.rsplit('\n\nInput: ', 1)[1])
    return request['headwords'] if 'headwords' in request else [request['headword']]


def pending_batches(data, current_batch=None, current_hash=None):
    import hashlib
    found = {}
    completed = completed_headword_requests(data)
    for path in sorted((Path(data)/'batches').glob('*.json')):
        raw = path.read_bytes()
        batch = json.loads(raw)
        same_id = batch['batch_id'] == current_batch
        if same_id and hashlib.sha256(raw).hexdigest() != current_hash:
            raise ValueError(f'Batch ID reused with different contents: {path}')
        if same_id:
            continue
        skipped = excluded_headwords(data, batch['batch_id'])
        for sense in batch.get('senses', batch.get('headwords', [])):
            if 'english_sense' not in sense and identity(sense['headword'], '', '')[0] in skipped:
                continue
            if 'english_sense' not in sense and any(batch['batch_id'] == batch_id and sense['headword'] in request_headwords(prompt) for batch_id, prompt, _ in completed):
                continue
            found.setdefault(fields(sense) if 'english_sense' in sense else identity(sense['headword'], '', ''), path)
    return found


def local_requests(roots, exclude_directory=None, data=None):
    found, seen = {}, set()
    completed = {(prompt, envelope) for _, prompt, envelope in completed_headword_requests(data)} if data is not None else set()
    excluded = Path(exclude_directory).resolve() if exclude_directory else None
    for root in roots:
        root = Path(root)
        if not root.exists():
            continue
        for path in root.rglob('*.request.txt'):
            resolved = path.resolve()
            if resolved in seen or (excluded and resolved.parent == excluded):
                continue
            seen.add(resolved)
            try:
                text = path.read_text(encoding='utf-8')
                envelope_path = path.with_name(path.name[:-len('.request.txt')] + '.envelope.json')
                if envelope_path.exists() and (text, envelope_path.read_text(encoding='utf-8')) in completed:
                    continue
                request = json.loads(text.rsplit('\n\nInput: ', 1)[1])
                keys = [fields(request)] if 'english_sense' in request else [identity(word, '', '') for word in request_headwords(text)]
            except (IndexError, KeyError, ValueError, TypeError) as error:
                raise ValueError(f'Cannot verify saved request: {path}') from error
            for key in keys:
                found.setdefault(key, path)
    return found


def check_conflicts(senses, sources):
    seen = set()
    for sense in senses:
        key = fields(sense)
        if key in seen:
            raise ValueError(f"Duplicate sense in batch: {sense['headword']}")
        seen.add(key)
        for label, entries in sources:
            conflict = key if key in entries else (key[0], '', '')
            if conflict in entries:
                raise ValueError(f"Sense already {label}: {sense['headword']} ({entries[conflict]})")


@contextmanager
def generation_lock(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory/'.generation.lock').open('a') as stream:
        try:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError('Another generation run is active in this workspace') from error
        try:
            yield
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
