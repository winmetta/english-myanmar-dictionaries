"""Select pilot headwords directly from a Wiktextract JSONL gzip dump."""
import argparse
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
from urllib.parse import quote
from src.pilot import WORDS


def has_burmese_translation(entry):
    containers = [entry] + [s for s in entry.get('senses', []) if isinstance(s, dict)]
    return any(isinstance(t, dict) and t.get('code') == 'my' and
               isinstance(t.get('word'), str) and t['word'].strip()
               for c in containers for t in c.get('translations', []))


def build(source, dump_date, output):
    if date.fromisoformat(dump_date).isoformat() != dump_date:
        raise ValueError('Expected dump date YYYY-MM-DD')
    with Path(source).open('rb') as stream:
        checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
    found = {word: set() for word in WORDS}
    with gzip.open(source, 'rt', encoding='utf-8') as stream:
        for line in stream:
            entry = json.loads(line)
            word = entry.get('word')
            if entry.get('lang_code') != 'en' or not isinstance(word, str):
                continue
            key = word.strip().casefold()
            if key in found and has_burmese_translation(entry):
                pos = entry.get('pos') or ''
                found[key].add((word, pos, 'https://en.wiktionary.org/wiki/' + quote(word.replace(' ', '_'), safe='')))
    records = [{'headword':word, 'entries':[{'headword':h,'pos':p or None,'url':u} for h,p,u in sorted(found[word])]}
               for word in WORDS if found[word]]
    result = {'source':'English Wiktionary via Wiktextract / Kaikki',
              'source_url':'https://kaikki.org/dictionary/rawdata.html', 'dump_date':dump_date,
              'dump_sha256':checksum,
              'selection':'hand-picked everyday and ambiguous headwords present in the Burmese-translation extract; not a frequency ranking',
              'headwords':records}
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write('\n')
    return len(records)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dump', type=Path, required=True)
    p.add_argument('--dump-date', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    print(f'Prepared {build(a.dump, a.dump_date, a.output)} headwords')

if __name__ == '__main__':
    main()
