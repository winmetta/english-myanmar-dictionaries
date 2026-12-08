"""Select ranked headwords and run reviewed single-sense batches safely."""
import argparse
from contextlib import closing
import hashlib
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from src.generate_senses import run as generate
from src.import_single import import_batch
from src.prepare_batch import build as prepare
from src.progress import archived, excluded_headwords, generation_lock, identity, local_requests, pending_batches
from src.headword_sources import resolve


TIER2_SOURCE = 'Ornagai V2 headwords with an exact Wiktionary match, alphabetical order'


def word_key(word):
    return identity(word, '', '')[0]


def source_words(data):
    path = data/'candidates'/'ngsl-1.2.jsonl'
    meta = json.loads((data/'candidates'/'ngsl-1.2.metadata.json').read_text(encoding='utf-8'))
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != meta['records_sha256']:
        raise ValueError('NGSL checksum mismatch')
    records = [json.loads(line) for line in raw.splitlines()]
    if len(records) != meta['headword_count'] or any(r['rank'] != i for i, r in enumerate(records, 1)):
        raise ValueError('Invalid NGSL rank sequence')
    _, _, wiki, _ = resolve(data, {r['headword'] for r in records})
    return records, wiki


def ornagai_words(data):
    """Tier 2 pool: Ornagai headwords with an exact Wiktionary match, alphabetical."""
    raw = (data/'candidates'/'ornagai-v2.jsonl').read_bytes()
    lines = raw.splitlines()
    metadata = json.loads(lines[0])['metadata']
    found = {}
    for line in lines[1:]:
        item = json.loads(line)
        if item['wiktionary_exact']:
            found.setdefault(word_key(item['headword']), item['headword'])
    words = sorted(found.values(), key=lambda word: (word.casefold(), word))
    _, wiki_meta, wiki, _ = resolve(data, set(words))
    if set(words) != wiki:
        raise ValueError('Ornagai headword lacks an exact Wiktionary match')
    return [{'headword': word, 'ornagai_position': number} for number, word in enumerate(words, 1)], hashlib.sha256(raw).hexdigest()


def selected_words(data):
    words = set()
    for path in sorted((data/'selections').glob('*.json')):
        selection = json.loads(path.read_text(encoding='utf-8'))
        words.update(word_key(item['headword']) for item in selection['headwords'])
    return words


def progress(data, roots):
    records, wiki = source_words(data)
    generated = {key[0] for key in archived(data)}
    pending = {key[0] for key in pending_batches(data)} - generated
    requested = {key[0] for key in local_requests(roots)} - generated
    reserved = selected_words(data) - generated - pending - requested
    unavailable = generated | pending | requested | reserved | excluded_headwords(data)
    eligible = [r for r in records if r['headword'] in wiki and word_key(r['headword']) not in unavailable]
    ornagai, _ = ornagai_words(data)
    eligible_ornagai = [r for r in ornagai if word_key(r['headword']) not in unavailable]
    return {'total':len(records), 'generated_headwords':len({word_key(r['headword']) for r in records} & generated),
            'selected_headwords':len({word_key(r['headword']) for r in records} & (pending | reserved)),
            'local_request_headwords':len({word_key(r['headword']) for r in records} & requested),
            'not_in_wiktionary':sum(r['headword'] not in wiki for r in records),
            'generated_all_tiers':len(generated),
            'eligible_by_tier':{'ngsl':len(eligible), 'ornagai':len(eligible_ornagai)},
            'eligible_headwords':len(eligible)+len(eligible_ornagai),
            'eligible':eligible, 'eligible_ornagai':eligible_ornagai}


def valid_id(batch_id):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', batch_id):
        raise ValueError('Batch ID must contain only letters, digits, hyphens or underscores')
    return batch_id


def select(data, roots, batch_id, count):
    if count < 1:
        raise ValueError('Count must be positive')
    with generation_lock(roots[0]):
        selection_dir = data/'selections'
        selection_dir.mkdir(parents=True, exist_ok=True)
        if batch_id is None:
            prefix = datetime.now().astimezone().strftime('%Y-%m-%d')
            used = {p.stem for directory in (selection_dir, data/'batches', data/'entries') for p in directory.glob('*')}
            sequence = 1
            while f'{prefix}-{sequence:03d}' in used:
                sequence += 1
            batch_id = f'{prefix}-{sequence:03d}'
        valid_id(batch_id)
        path = selection_dir/f'{batch_id}.json'
        if (data/'batches'/f'{batch_id}.json').exists():
            raise FileExistsError('Batch ID already exists')
        state = progress(data, roots)
        ngsl_hash = hashlib.sha256((data/'candidates'/'ngsl-1.2.jsonl').read_bytes()).hexdigest()
        # A batch draws from one tier only: NGSL first, Ornagai once NGSL has nothing left.
        if state['eligible']:
            pool, extra = state['eligible'], {'source':'NGSL 1.2 SFI rank'}
        else:
            pool, ornagai_hash = state['eligible_ornagai'], ornagai_words(data)[1]
            extra = {'source':TIER2_SOURCE, 'tier':'ornagai', 'ornagai_sha256':ornagai_hash}
        if len(pool) < count:
            raise ValueError(f"Only {len(pool)} eligible headwords remain in the current tier")
        result = {'batch_id':batch_id, **extra, 'ngsl_sha256':ngsl_hash, 'headwords':pool[:count]}
        with path.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
    return path


def validate_selection(data, batch_id):
    selection_path = data/'selections'/f'{batch_id}.json'
    selection = json.loads(selection_path.read_text(encoding='utf-8'))
    if selection['batch_id'] != batch_id:
        raise ValueError('Selection batch ID mismatch')
    current_hash = hashlib.sha256((data/'candidates'/'ngsl-1.2.jsonl').read_bytes()).hexdigest()
    if selection.get('tier') == 'ornagai':
        pool, ornagai_hash = ornagai_words(data)
        positions = {(r['headword'], r['ornagai_position']) for r in pool}
        numbers = [r.get('ornagai_position') for r in selection['headwords']]
        if (selection['source'] != TIER2_SOURCE or selection['ngsl_sha256'] != current_hash
                or selection['ornagai_sha256'] != ornagai_hash or not selection['headwords']
                or any((r['headword'], r['ornagai_position']) not in positions for r in selection['headwords'])
                or numbers != sorted(set(numbers))):
            raise ValueError('Selection does not match the source snapshots')
        return selection
    current, wiki = source_words(data)
    ranks = {(r['headword'], r['rank']) for r in current}
    if selection['ngsl_sha256'] != current_hash or not selection['headwords'] or any((r['headword'], r['rank']) not in ranks or r['headword'] not in wiki for r in selection['headwords']):
        raise ValueError('Selection does not match the source snapshots')
    selection_ranks = [r['rank'] for r in selection['headwords']]
    if selection_ranks != sorted(set(selection_ranks)):
        raise ValueError('Selection contains duplicate or out-of-order ranks')
    return selection


def batch_content(selection, batch_id, senses_path):
    if senses_path is None:
        return {'batch_id': batch_id, 'selection': selection['source'], 'ngsl_sha256': selection['ngsl_sha256'],
                'headwords': selection['headwords'], 'english_variety': 'en-US', 'max_senses': 3,
                'request_mode': 'headword_array_v1',
                **({'tier': 'ornagai', 'ornagai_sha256': selection['ornagai_sha256']} if selection.get('tier') == 'ornagai' else {})}
    senses = json.loads(Path(senses_path).read_text(encoding='utf-8'))
    if not isinstance(senses, list) or [s.get('headword') for s in senses] != [s['headword'] for s in selection['headwords']]:
        raise ValueError('Senses must cover the selected headwords exactly and in order')
    if any(not all(isinstance(s.get(k), str) and s[k].strip() for k in ('headword','part_of_speech','english_sense')) for s in senses):
        raise ValueError('Every selected headword needs a part of speech and English sense')
    return {'batch_id':batch_id, 'selection':'NGSL 1.2 SFI rank; reviewed one-sense inputs',
            'ngsl_sha256':selection['ngsl_sha256'], 'ngsl_headwords':selection['headwords'],
            'english_variety':'en-US', 'sense_provenance':'Independently supplied English senses',
            'review_status':'draft_needs_review', 'senses':senses}


def make_batch(data, roots, batch_id, senses_path=None):
    valid_id(batch_id)
    with generation_lock(roots[0]):
        selection = validate_selection(data, batch_id)
        blocked = {key[0] for key in archived(data)} | {key[0] for key in pending_batches(data)} | {key[0] for key in local_requests(roots)}
        if any(word_key(item['headword']) in blocked for item in selection['headwords']):
            raise ValueError('A selected headword has since been archived, selected or requested')
        batch = batch_content(selection, batch_id, senses_path)
        path = data/'batches'/f'{batch_id}.json'
        with path.open('x', encoding='utf-8') as stream:
            json.dump(batch, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
    return path


def run_multisense(data, roots, batch_path, model, run_dir):
    batch_id = batch_path.stem
    from src.headword_registry import build
    batch = json.loads(batch_path.read_text(encoding='utf-8'))
    if batch.get('request_mode') == 'headword_array_v1':
        from src.multiword_run import run
    else:
        from src.multisense_run import run
    archive = data/'entries'/f'{batch_id}.jsonl'
    registry = run_dir/'registry.db'
    if archive.exists() or registry.exists():
        raise FileExistsError('An output already exists; preserve it and follow recovery instructions')
    run(batch_path, run_dir/'responses', model, data, roots)
    try:
        build(data, registry)
    except Exception as error:
        raise RuntimeError(f'Archive saved at {archive}; rebuild registry with src.headword_registry: {error}') from error
    return


def run_batch(data, roots, batch_id, model):
    valid_id(batch_id)
    batch_path = data/'batches'/f'{batch_id}.json'
    run_dir = roots[0]/'batch-runner'/batch_id
    run_dir.mkdir(parents=True, exist_ok=True)
    batch = json.loads(batch_path.read_text(encoding='utf-8'))
    if 'headwords' in batch and 'senses' not in batch:
        return run_multisense(data, roots, batch_path, model, run_dir)
    source = run_dir/'input.db'
    review = run_dir/'review.db'
    archive = data/'entries'/f'{batch_id}.jsonl'
    registry = run_dir/'registry.db'
    if review.exists() or archive.exists() or registry.exists():
        raise FileExistsError('An import output already exists; preserve it and follow the documented recovery steps')
    if source.exists():
        with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro', uri=True)) as db:
            metadata = dict(db.execute('SELECT key,value FROM meta'))
            actual = sorted(db.execute('SELECT headword,part_of_speech,english_sense FROM entries'))
        batch = json.loads(batch_path.read_text(encoding='utf-8'))
        expected = sorted((s['headword'],s['part_of_speech'],s['english_sense']) for s in batch['senses'])
        if metadata.get('batch_sha256') != hashlib.sha256(batch_path.read_bytes()).hexdigest() or actual != expected:
            raise ValueError('Existing input does not match the batch; preserve it')
    else:
        prepare(batch_path, data/'candidates'/'ornagai-v2.jsonl', data/'pilot-headwords.json', source, roots)
    generate(source, run_dir/'responses', model, data, roots)
    import_batch(source, run_dir/'responses', model, (review, archive, registry), data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path('data'))
    parser.add_argument('--run-root', type=Path, action='append', help='Additional local run directory to scan')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('status')
    pick = sub.add_parser('select'); pick.add_argument('--count', type=int, required=True); pick.add_argument('--batch')
    make = sub.add_parser('prepare'); make.add_argument('--batch', required=True); make.add_argument('--senses', type=Path, help='Legacy independently reviewed single senses')
    execute = sub.add_parser('run'); execute.add_argument('--batch', required=True); execute.add_argument('--model', required=True)
    args = parser.parse_args()
    roots = [Path('dist'), *(args.run_root or [])]
    if args.command == 'status':
        state = progress(args.data, roots); state.pop('eligible'); state.pop('eligible_ornagai')
        print(json.dumps(state, indent=2))
    elif args.command == 'select':
        print(select(args.data, roots, args.batch, args.count).stem)
    elif args.command == 'prepare':
        print(make_batch(args.data, roots, args.batch, args.senses))
    else:
        run_batch(args.data, roots, args.batch, args.model)


if __name__ == '__main__':
    main()
