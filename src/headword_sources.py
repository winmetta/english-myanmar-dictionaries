"""Resolve exact headword membership in the recorded source snapshots."""
import gzip
import hashlib
import json
from pathlib import Path


def resolve(data, words, ornagai_path=None):
    data = Path(data)
    ornagai_path = Path(ornagai_path) if ornagai_path else data/'candidates'/'ornagai-v2.jsonl'
    with ornagai_path.open(encoding='utf-8') as stream:
        ornagai = json.loads(next(stream))['metadata']
        matches = {item['headword'] for item in map(json.loads, stream) if item['headword'] in words}
    directory = data/'candidates'
    path = directory/'wiktionary-en-2026-10-01.jsonl.gz'
    metadata = json.loads((directory/'wiktionary-en-2026-10-01.metadata.json').read_text(encoding='utf-8'))
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != metadata['headwords_sha256']:
            raise ValueError('Wiktionary headword checksum mismatch')
    if metadata['dump_sha256'] != ornagai['wiktionary_dump_sha256']:
        raise ValueError('Wiktionary and Ornagai comparison snapshots differ')
    wiktionary = set()
    with gzip.open(path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            word = json.loads(line)
            if word in words:
                wiktionary.add(word)
    return ornagai, metadata, wiktionary, matches
