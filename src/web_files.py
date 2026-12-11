"""Build the slim, alphabetical JSON files the English–Myanmar Dictionary web page reads.

The page (winmetta-platform, docs/english-myanmar-dictionary.md §6) fetches one file per first
letter plus a manifest, from a CDN folder named after the release tag. This reads a release
database, keeps only what the page shows, and refuses data it cannot describe honestly.
The files keep each record's own `review_status`; nothing here marks anything as reviewed.
"""
import argparse
from contextlib import closing
import gzip
import hashlib
import json
import re
import shutil
import sqlite3
import tarfile
import unicodedata
from pathlib import Path

from src.package_release import ROOT, read_version

FORMAT_VERSION = 1
LETTERS = [*'abcdefghijklmnopqrstuvwxyz', 'other']
# A letter file above this many bytes is split by the second letter (the design estimated 700 KB; measured on 0.1.0 data, see README).
DEFAULT_MAX_BYTES = 800_000


def normalize(text):
    """What the page compares a headword as: NFC, lower case, single spaces (matches match.ts)."""
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', text).strip()).lower()


def letter_of(headword):
    first = normalize(headword)[:1]
    return first if re.fullmatch('[a-z]', first) else 'other'


def sense_id(headword, index):
    return f'{headword.encode("utf-8").hex()}-{index}'


def read_senses(database):
    """Every sense from a release database, as the page's records."""
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            'SELECT e.headword, e.sense_index, e.part_of_speech, e.english_sense, e.burmese_translation,'
            ' e.review_status, e.usage_note AS entry_note, x.burmese_sense, x.usage_note AS explanation_note'
            ' FROM entries e LEFT JOIN sense_explanations x USING(headword, sense_index)').fetchall()
    senses, seen = [], set()
    for row in rows:
        headword, index = row['headword'], row['sense_index']
        key = sense_id(headword, index)
        if key in seen:
            raise ValueError(f'Duplicate sense {key}')
        seen.add(key)
        for field in ('headword', 'part_of_speech', 'english_sense', 'review_status'):
            if not (row[field] or '').strip():
                raise ValueError(f'Sense {key} has an empty {field}')
        senses.append({'id': key, 'headword': headword, 'index': index, 'pos': row['part_of_speech'],
                       'english': row['english_sense'], 'burmese': row['burmese_translation'] or None,
                       'explanation': row['burmese_sense'] or None,
                       'note': row['explanation_note'] or row['entry_note'] or None,
                       'status': row['review_status']})
    senses.sort(key=lambda s: (normalize(s['headword']), s['headword'], s['index']))
    return senses


def encode(document):
    return json.dumps(document, ensure_ascii=False, separators=(',', ':')) + '\n'


def split_letter(letter, senses):
    """Parts of a large letter by second letter. `prefix` is what a part's headwords start with: two
    letters, or the first letter alone for headwords with no letter second (parts are never empty)."""
    parts = {}
    for sense in senses:
        key = normalize(sense['headword'])
        second = key[1:2]
        prefix = letter + second if re.fullmatch('[a-z]', second) else letter
        parts.setdefault(prefix, []).append(sense)
    # Parts follow their first headword, so browsing in manifest order stays alphabetical (the rest part
    # can hold accented second letters, which sort after `z`).
    return dict(sorted(parts.items(), key=lambda part: normalize(part[1][0]['headword'])))


def build(database, output, max_bytes=DEFAULT_MAX_BYTES, tag=None):
    """Write the manifest and letter files into a new `output` folder. Returns the manifest."""
    output = Path(output).resolve()
    release = tag or f'v{read_version()}'
    by_letter = {letter: [] for letter in LETTERS}
    for sense in read_senses(database):
        by_letter[letter_of(sense['headword'])].append(sense)
    output.mkdir(parents=True, exist_ok=False)
    files = []

    def write(letter, name, senses, prefix=None):
        (output / name).write_text(encode({'v': FORMAT_VERSION, 'release': release, 'letter': letter,
                                           'senses': senses}), encoding='utf-8')
        entry = {'letter': letter, **({'prefix': prefix} if prefix else {}), 'file': name, 'senses': len(senses)}
        files.append(entry)

    for letter in LETTERS:
        senses = by_letter[letter]
        if not senses:
            continue
        probe = len(encode({'v': FORMAT_VERSION, 'release': release, 'letter': letter, 'senses': senses}).encode())
        if probe <= max_bytes or letter == 'other':
            write(letter, f'{letter}.json', senses)
            continue
        for prefix, part in split_letter(letter, senses).items():
            write(letter, f'{prefix}.json' if len(prefix) == 2 else f'{letter}-rest.json', part, prefix)
    if not files:
        raise ValueError('The database has no senses')
    manifest = {'v': FORMAT_VERSION, 'release': release, 'mock': False, 'files': files}
    (output / 'manifest.json').write_text(encode(manifest), encoding='utf-8')
    shutil.copyfile(ROOT / 'LICENSE-DATA.md', output / 'LICENSE-DATA.md')
    return manifest


def archive(folder):
    """A reproducible .tar.gz of the folder next to it, with SHA256SUMS of every file inside."""
    folder = Path(folder).resolve()
    names = sorted(p.name for p in folder.iterdir() if p.name != 'SHA256SUMS')
    sums = ''.join(f'{hashlib.sha256((folder / n).read_bytes()).hexdigest()}  {n}\n' for n in names)
    (folder / 'SHA256SUMS').write_text(sums, encoding='utf-8')
    target = folder.parent / f'{folder.name}.tar.gz'
    # mtime 0 in both the gzip header and the tar entries, so the same files give the same bytes.
    with target.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as zipped, \
            tarfile.open(fileobj=zipped, mode='w', format=tarfile.PAX_FORMAT) as tar:
        for name in sorted(p.name for p in folder.iterdir()):
            info = tar.gettarinfo(folder / name, arcname=f'{folder.name}/{name}')
            info.mtime, info.uid, info.gid, info.uname, info.gname, info.mode = 0, 0, 0, '', '', 0o644
            with (folder / name).open('rb') as stream:
                tar.addfile(info, stream)
    return target


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True, help='a new folder, for example dist/web-v0.1.0')
    p.add_argument('--max-bytes', type=int, default=DEFAULT_MAX_BYTES)
    p.add_argument('--archive', action='store_true', help='also write OUTPUT.tar.gz with SHA256SUMS')
    a = p.parse_args()
    manifest = build(a.database, a.output, a.max_bytes)
    total = sum(f['senses'] for f in manifest['files'])
    print(f'{total} senses in {len(manifest["files"])} files for {manifest["release"]}')
    if a.archive:
        print(archive(a.output))

if __name__ == '__main__':
    main()
