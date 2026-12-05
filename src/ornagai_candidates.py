"""Compare local Ornagai candidate headwords with an English Wiktextract dump."""
import argparse
from datetime import date
import gzip
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def match_headwords(dump, words):
    keys = {word.casefold() for word in words}
    exact, folded = set(), set()
    with gzip.open(dump, 'rt', encoding='utf-8') as stream:
        for line in stream:
            entry = json.loads(line)
            word = entry.get('word')
            if entry.get('lang_code') != 'en' or not isinstance(word, str):
                continue
            if word in words:
                exact.add(word)
            if word.casefold() in keys:
                folded.add(word.casefold())
    return exact, folded


def build(database, archive, dump, dump_date, output):
    if date.fromisoformat(dump_date).isoformat() != dump_date:
        raise ValueError('Expected dump date YYYY-MM-DD')
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True)) as db:
        source = db.execute("SELECT input_sha256 FROM sources WHERE id='ornagai'").fetchone()
        if not source or source[0] != sha256(archive):
            raise ValueError('Ornagai archive does not match review database')
        words = {row[0] for row in db.execute("SELECT DISTINCT headword FROM entries WHERE source_id='ornagai'") if row[0]}
    exact, folded = match_headwords(dump, words)
    metadata = {'source': 'Ornagai V2 sample database',
                'source_url': 'https://github.com/saturngod/ornagai-V2/tree/master/sample-database',
                'upstream_repository_license': 'MIT',
                'upstream_license_url': 'https://github.com/saturngod/ornagai-V2/blob/master/License',
                'archive_sha256': source[0], 'wiktionary_dump_date': dump_date,
                'wiktionary_dump_sha256': sha256(dump),
                'comparison': 'Exact and Unicode casefold matches against English-language Wiktextract headwords; no sense or translation comparison.'}
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps({'metadata': metadata}, ensure_ascii=False) + '\n')
        for word in sorted(words):
            record = {'headword': word, 'wiktionary_exact': word in exact,
                      'wiktionary_casefold': word.casefold() in folded}
            stream.write(json.dumps(record, ensure_ascii=False) + '\n')
    return len(words), len(exact), sum(word.casefold() in folded for word in words)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-db', type=Path, required=True)
    parser.add_argument('--ornagai-archive', type=Path, required=True)
    parser.add_argument('--wiktionary-dump', type=Path, required=True)
    parser.add_argument('--dump-date', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print('Candidates, exact matches, casefold matches:', *build(args.review_db, args.ornagai_archive, args.wiktionary_dump, args.dump_date, args.output))


if __name__ == '__main__':
    main()
