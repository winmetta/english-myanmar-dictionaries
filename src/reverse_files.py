"""Build the files the English–Myanmar Dictionary page reads for the Burmese → English direction.

The page (winmetta-platform, docs/english-myanmar-dictionary.md §13) looks a Burmese word up in the
Burmese meaning (the gloss) of every sense. This reads a release database, indexes each gloss by a
match key (`src.match_key`) and writes shard files named by a prefix of that key, each holding the
complete sense records, so one request answers a lookup. The records are the same as the English
letter files (`src.web_files`): same sense ID, same `review_status`. Nothing here marks anything as
reviewed.

Entries per sense: each alternative of a gloss (split at ` / `, `၊` and `;`, without a trailing
note in brackets) is an entry of kind 0; each space-separated word after the first of an alternative
starts an entry of kind 1 (the rest of the alternative from that word on).
"""
import argparse
import re
import shutil
from pathlib import Path

from src.match_key import KEY_VERSION, match_key, stem_of
from src.package_release import ROOT, read_version
from src.web_files import FORMAT_VERSION, archive, encode, read_senses

# A shard above this many bytes is split by the next code point of the key (measured on 0.1.0: 340
# files, the largest 234 KB, two code points deep at most, 9.5 MB in all).
DEFAULT_MAX_BYTES = 300_000
# The page only looks a word up when it has at least this many code points, so a shard is one file.
MIN_QUERY = 2
_ALTERNATIVES = re.compile(r'\s/\s|[၊;]')
_TRAILING_NOTE = re.compile(r'\s*\([^)]*\)\s*$')


def alternatives(gloss):
    parts = [_TRAILING_NOTE.sub('', part).strip() for part in _ALTERNATIVES.split(gloss)]
    return [part for part in parts if part] or [gloss.strip()]


def entries_of(sense):
    """The (key, stem, kind) entries of a sense; empty when it has no gloss."""
    if not sense['burmese']:
        return []
    found, seen = [], set()
    for alt in alternatives(sense['burmese']):
        words = alt.split()
        for at in range(len(words) or 1):
            key = match_key(' '.join(words[at:]) if words else alt)
            kind = 0 if at == 0 else 1
            if key and (key, kind) not in seen:
                seen.add((key, kind))
                found.append((key, stem_of(key) if kind == 0 else key, kind))
    return found


def hexname(prefix):
    return '_'.join(f'{ord(c):04x}' for c in prefix)


def build(database, output, max_bytes=DEFAULT_MAX_BYTES, tag=None):
    """Write the manifest and shard files into a new `output` folder. Returns the manifest."""
    output = Path(output).resolve()
    release = tag or f'v{read_version()}'
    senses = read_senses(database)
    items = [(key, stem, kind, sense) for sense in senses for key, stem, kind in entries_of(sense)]
    if not items:
        raise ValueError('The database has no Burmese meanings')
    output.mkdir(parents=True, exist_ok=False)
    files = []

    def document(prefix, group):
        by_id = {}
        for key, stem, kind, sense in group:
            by_id.setdefault(sense['id'], {**sense, 'm': []})['m'].append([key, stem, kind])
        records = sorted(by_id.values(), key=lambda r: (min(m[0] for m in r['m']), r['headword'], r['index']))
        return {'v': FORMAT_VERSION, 'keyVersion': KEY_VERSION, 'release': release, 'prefix': prefix,
                'senses': records}

    def write(prefix, group, rest=False):
        doc = document(prefix, group)
        name = f'u{hexname(prefix)}{"_rest" if rest else ""}.json'
        (output / name).write_text(encode(doc), encoding='utf-8')
        files.append({'prefix': prefix, **({'rest': True} if rest else {}), 'file': name,
                      'senses': len(doc['senses'])})

    def place(prefix, group):
        if len(encode(document(prefix, group)).encode()) <= max_bytes or all(len(g[0]) <= len(prefix) for g in group):
            write(prefix, group)
            return
        children, rest = {}, []
        for item in group:
            (children.setdefault(item[0][:len(prefix) + 1], []) if len(item[0]) > len(prefix) else rest).append(item)
        if rest:
            write(prefix, rest, rest=True)
        for child in sorted(children):
            place(child, children[child])

    roots = {}
    for item in items:
        roots.setdefault(item[0][:1], []).append(item)
    for prefix in sorted(roots):
        place(prefix, roots[prefix])
    files.sort(key=lambda f: (f['prefix'], f.get('rest', False)))
    manifest = {'v': FORMAT_VERSION, 'keyVersion': KEY_VERSION, 'release': release, 'mock': False,
                'minQuery': MIN_QUERY, 'files': files}
    (output / 'manifest.json').write_text(encode(manifest), encoding='utf-8')
    shutil.copyfile(ROOT / 'LICENSE-DATA.md', output / 'LICENSE-DATA.md')
    return manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True, help='a new folder, for example dist/web-reverse-v0.1.0')
    p.add_argument('--max-bytes', type=int, default=DEFAULT_MAX_BYTES)
    p.add_argument('--archive', action='store_true', help='also write OUTPUT.tar.gz with SHA256SUMS')
    a = p.parse_args()
    manifest = build(a.database, a.output, a.max_bytes)
    sizes = [(a.output / f['file']).stat().st_size for f in manifest['files']]
    print(f'{len(manifest["files"])} files for {manifest["release"]}, {sum(sizes)} bytes, largest {max(sizes)}')
    if a.archive:
        print(archive(a.output))


if __name__ == '__main__':
    main()
