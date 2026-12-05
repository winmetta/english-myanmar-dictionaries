"""Extract English headwords only from a Wiktextract gzip dump."""
import argparse
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path


def extract(dump, dump_date, output, metadata_output):
    if date.fromisoformat(dump_date).isoformat() != dump_date:
        raise ValueError('Expected dump date YYYY-MM-DD')
    dump, output, metadata_output = Path(dump), Path(output), Path(metadata_output)
    if output.resolve() == metadata_output.resolve():
        raise ValueError('Output and metadata must have different paths')
    if output.exists() or metadata_output.exists():
        raise FileExistsError('Output or metadata already exists')
    with dump.open('rb') as stream:
        checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
    words = set()
    with gzip.open(dump, 'rt', encoding='utf-8') as stream:
        for line in stream:
            entry = json.loads(line)
            word = entry.get('word')
            if entry.get('lang_code') == 'en' and isinstance(word, str) and word.strip():
                words.add(word)
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata_output.parent.mkdir(parents=True, exist_ok=True)
    created_output = created_metadata = False
    try:
        with output.open('xb') as raw:
            created_output = True
            with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as compressed:
                for word in sorted(words):
                    compressed.write((json.dumps(word, ensure_ascii=False) + '\n').encode('utf-8'))
        with output.open('rb') as stream:
            output_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
        metadata = {'source': 'English Wiktionary via Kaikki/Wiktextract',
            'source_url': 'https://kaikki.org/dictionary/rawdata.html', 'dump_date': dump_date,
            'dump_sha256': checksum, 'headwords_sha256': output_sha, 'headword_count': len(words),
            'format': 'gzip-compressed JSON strings, one exact English headword per line',
            'selection': 'all English-language word values excluding blank strings; case-sensitive exact deduplication'}
        with metadata_output.open('x', encoding='utf-8') as stream:
            created_metadata = True
            json.dump(metadata, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
    except BaseException:
        if created_output:
            output.unlink(missing_ok=True)
        if created_metadata:
            metadata_output.unlink(missing_ok=True)
        raise
    return len(words)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, required=True)
    parser.add_argument('--dump-date', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    args = parser.parse_args()
    print(f'Extracted {extract(args.dump, args.dump_date, args.output, args.metadata)} English headwords')


if __name__ == '__main__':
    main()
