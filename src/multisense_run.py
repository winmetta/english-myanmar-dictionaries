"""Generate and archive one complete, resumable response per headword."""
import hashlib
import json
import os
import tempfile
import subprocess
from pathlib import Path

from src.headword_sources import resolve
from src.multisense import make_prompt, validate
from src.progress import archived, generation_lock, identity, local_requests, pending_batches


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def request_for(word, maximum):
    return 'Answer directly with JSON. Do not use tools, create plans, read or change files. ' + make_prompt(word, maximum)



def initialize(directory, raw_batch, model, maximum):
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory/'manifest.json'
    manifest = {'batch_sha256': digest(raw_batch), 'requested_model': model,
                'prompt_sha256': digest(request_for('manifest', maximum).encode())}
    if manifest_path.exists():
        if json.loads(manifest_path.read_text(encoding='utf-8')) != manifest:
            raise ValueError('Response manifest differs from batch, model or prompt')
    else:
        if any(directory.iterdir()):
            raise ValueError('Nonempty response directory has no manifest')
        with manifest_path.open('x', encoding='utf-8') as f:
            json.dump(manifest, f, indent=2)


def validate_batch(batch_path, data, batch):
    words = [item['headword'] for item in batch['headwords']]
    if not words or len({identity(w, '', '')[0] for w in words}) != len(words):
        raise ValueError('Duplicate or empty headword selection')
    selection = json.loads((data/'selections'/f"{batch['batch_id']}.json").read_text(encoding='utf-8'))
    ngsl = (data/'candidates'/'ngsl-1.2.jsonl').read_bytes()
    if (selection['batch_id'] != batch['batch_id'] or selection['headwords'] != batch['headwords']
            or selection['ngsl_sha256'] != batch['ngsl_sha256'] or digest(ngsl) != batch['ngsl_sha256']):
        raise ValueError('Batch differs from its selection or NGSL snapshot')
    maximum = batch['max_senses']
    for word in words:
        make_prompt(word, maximum)
    if batch_path.stem != batch['batch_id']:
        raise ValueError('Batch ID does not match filename')
    candidate, wiki_meta, wiki, _ = resolve(data, set(words))
    if set(words) != wiki:
        raise ValueError('Batch contains headword without exact source match')
    return words, maximum, candidate, wiki_meta


def prepare_context(batch_path, directory, model, data, roots):
    raw_batch = batch_path.read_bytes()
    batch = json.loads(raw_batch)
    words, maximum, candidate, wiki_meta = validate_batch(batch_path, data, batch)
    initialize(directory, raw_batch, model, maximum)
    blocked = {k[0] for k in archived(data)} | {k[0] for k in pending_batches(data, batch['batch_id'], digest(raw_batch))} | {k[0] for k in local_requests(roots, directory)}
    for word in words:
        if identity(word, '', '')[0] in blocked:
            raise ValueError(f'Headword already archived, selected or requested: {word}')
    return {'batch': batch, 'raw_batch': raw_batch, 'words': words, 'maximum': maximum,
            'candidate': candidate, 'wiki_meta': wiki_meta, 'directory': directory, 'model': model}


def get_envelope(word, request, model, paths, existed, timeout=180):
    process_path, envelope_path = paths
    if envelope_path.exists():
        envelope_text = envelope_path.read_text(encoding='utf-8')
    else:
        if existed and not process_path.exists():
            raise ValueError(f'Uncertain prior request for {word}; inspect before retrying')
        if process_path.exists():
            process = json.loads(process_path.read_text(encoding='utf-8'))
        else:
            result = subprocess.run(['agy', '--model', model, '--output-format', 'json', '--print', request], capture_output=True, text=True, encoding='utf-8', check=False, timeout=timeout)
            process = {'returncode': result.returncode, 'stdout': result.stdout}
            with process_path.open('x', encoding='utf-8') as f:
                json.dump(process, f, ensure_ascii=False)
        if process['returncode'] != 0:
            raise ValueError(f'CLI failed for {word}; preserve process output')
        envelope_text = process['stdout']
        json.loads(envelope_text)
        with envelope_path.open('x', encoding='utf-8') as f:
            f.write(envelope_text)
    return envelope_text


def read_response(word, directory, model, maximum):
    stem = word.encode('utf-8').hex()
    request_path = directory/f'{stem}.request.txt'
    process_path = directory/f'{stem}.process.json'
    envelope_path = directory/f'{stem}.envelope.json'
    request = request_for(word, maximum)
    existed = request_path.exists()
    if existed and request_path.read_text(encoding='utf-8') != request:
        raise ValueError(f'Request differs for {word}')
    if not existed and (process_path.exists() or envelope_path.exists()):
        raise ValueError(f'Missing original request for {word}; preserve saved output')
    if not existed:
        with request_path.open('x', encoding='utf-8') as f:
            f.write(request)
    envelope_text = get_envelope(word, request, model, (process_path, envelope_path), existed)
    envelope = json.loads(envelope_text)
    if envelope.get('status') != 'SUCCESS':
        raise ValueError(f'Generation failed for {word}; preserve envelope')
    answer = envelope['response'].strip()
    if answer.startswith('```json') and answer.endswith('```'):
        answer = answer[7:-3].strip()
    result = json.loads(answer)
    senses = validate(word, result, maximum)
    return stem, request, envelope_text, answer, senses


def make_records(word, response, context):
    stem, request, envelope_text, answer, senses = response
    batch, raw_batch = context['batch'], context['raw_batch']
    candidate, wiki_meta, model = context['candidate'], context['wiki_meta'], context['model']
    records = []
    for index, sense in enumerate(senses):
        entry = {'headword': word, 'sense_index': index, 'part_of_speech': sense['part_of_speech'],
                 'english_sense': sense['english_sense'], 'burmese_translation': sense['burmese_translation'],
                 'original_translation': sense['burmese_translation'], 'review_status': 'unreviewed',
                 'original_english_sense': sense['english_sense'], 'usage_note': None}
        explanation = {'headword': word, 'sense_index': index, 'burmese_sense': sense['burmese_sense'],
                       'suggested_translation': sense['burmese_translation'], 'usage_note': sense['usage_note'],
                       'raw_response': answer, 'response_sha256': digest(answer.encode()),
                       'model': model, 'review_status': 'unreviewed'}
        metadata = {'batch_id': batch['batch_id'], 'batch_sha256': digest(raw_batch),
                    'wiktionary_dump_sha256': candidate['wiktionary_dump_sha256'],
                    'ornagai_archive_sha256': candidate['archive_sha256'],
                    'wiktionary_headwords_sha256': wiki_meta['headwords_sha256']}
        records.append({'id': f'{stem}-{index}', 'entry': entry, 'explanation': explanation,
                        'response_sense_index': index,
                        'request': {'capture': 'captured verbatim', 'prompt': request, 'requested_model': model,
                                    'source_sha256': digest(raw_batch), 'input_metadata': metadata},
                        'response_envelope_original': envelope_text,
                        'response_envelope_sha256': digest(envelope_text.encode())})
    return records


def write_archive(archive, records):
    # Publish only after all records are written, without replacing an existing archive.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=archive.parent,
                                         prefix='.archive-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            for record in records:
                stream.write(json.dumps(record, ensure_ascii=False) + '\n')
        os.link(temporary, archive)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def run(batch_path, directory, model, data, roots):
    batch_path, directory, data = Path(batch_path), Path(directory), Path(data)
    with generation_lock(roots[0]):
        context = prepare_context(batch_path, directory, model, data, roots)
        records = []
        for word in context['words']:
            response = read_response(word, directory, model, context['maximum'])
            records.extend(make_records(word, response, context))
        archive = data/'entries'/f"{context['batch']['batch_id']}.jsonl"
        write_archive(archive, records)
        return archive
