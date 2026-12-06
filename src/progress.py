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


def archived(data):
    found = {}
    for path in sorted((Path(data)/'entries').glob('*.jsonl')):
        for line in path.read_text(encoding='utf-8').splitlines():
            record = json.loads(line)
            request = json.loads(record['request']['prompt'].rsplit('\n\nInput: ', 1)[1])
            found[fields(request)] = (path, record['request'].get('input_metadata', {}).get('batch_id'))
    return found


def pending_batches(data, current_batch=None, current_hash=None):
    import hashlib
    found = {}
    for path in sorted((Path(data)/'batches').glob('*.json')):
        raw = path.read_bytes()
        batch = json.loads(raw)
        same_id = batch['batch_id'] == current_batch
        if same_id and hashlib.sha256(raw).hexdigest() != current_hash:
            raise ValueError(f'Batch ID reused with different contents: {path}')
        if same_id:
            continue
        for sense in batch['senses']:
            found.setdefault(fields(sense), path)
    return found


def local_requests(roots, exclude_directory=None):
    found, seen = {}, set()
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
                request = json.loads(path.read_text(encoding='utf-8').rsplit('\n\nInput: ', 1)[1])
                key = fields(request)
            except (IndexError, KeyError, ValueError, TypeError) as error:
                raise ValueError(f'Cannot verify saved request: {path}') from error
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
            if key in entries:
                raise ValueError(f"Sense already {label}: {sense['headword']} ({entries[key]})")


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
