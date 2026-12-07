"""Generate a batch of headwords in one request, preserving the full response."""
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from src.multisense import make_batch_prompt, validate, validate_batch as validate_response
from src.multisense_run import digest, get_envelope, make_records, validate_batch, write_archive
from src.progress import archived, excluded_headwords, generation_lock, identity, local_requests, pending_batches


def save_envelope(path, text):
    if path.exists():
        if path.read_text(encoding='utf-8') != text:
            raise ValueError('Existing archived envelope differs; preserve it')
        return
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.envelope-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(text)
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def initialize(directory, raw_batch, model, prompt):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory/'manifest.json'
    manifest = {'batch_sha256':digest(raw_batch), 'requested_model':model,
                'prompt_sha256':digest(prompt.encode())}
    if path.exists():
        if json.loads(path.read_text(encoding='utf-8')) != manifest:
            raise ValueError('Response manifest differs from batch, model or prompt')
    else:
        if any(directory.iterdir()):
            raise ValueError('Nonempty response directory has no manifest')
        with path.open('x', encoding='utf-8') as f:
            json.dump(manifest, f, indent=2)


def obtain(directory, prompt, model):
    request = directory/'batch.request.txt'
    process = directory/'batch.process.json'
    envelope = directory/'batch.envelope.json'
    existed = request.exists()
    if existed and request.read_text(encoding='utf-8') != prompt:
        raise ValueError('Saved batch request differs')
    if not existed and (process.exists() or envelope.exists()):
        raise ValueError('Missing original batch request; preserve saved output')
    if not existed:
        with request.open('x', encoding='utf-8') as f:
            f.write(prompt)
    timing = directory/'batch.timing.json'
    if timing.exists() or envelope.exists() or process.exists():
        return get_envelope('batch', prompt, model, (process, envelope), existed, timeout=3600)
    started = datetime.now(timezone.utc)
    clock = time.monotonic()
    try:
        return get_envelope('batch', prompt, model, (process, envelope), existed, timeout=3600)
    finally:
        with timing.open('x', encoding='utf-8') as f:
            json.dump({'started_utc': started.isoformat(), 'wall_seconds': round(time.monotonic() - clock, 3)}, f, indent=2)


def write_performance(path, batch, model, prompt, text, envelope, senses, timing, excluded=0):
    # Wall time exists only for the run that made the request; a resumed run records null.
    wall = json.loads(timing.read_text(encoding='utf-8')) if timing.exists() else {}
    record = {'batch_id': batch['batch_id'], 'requested_model': model, 'headwords': len(batch['headwords']),
              'excluded_headwords': excluded, 'senses': senses, 'wall_seconds': wall.get('wall_seconds'), 'started_utc': wall.get('started_utc'),
              'agy_duration_seconds': envelope.get('duration_seconds'), 'agy_num_turns': envelope.get('num_turns'),
              'usage': envelope.get('usage'), 'request_characters': len(prompt),
              'response_characters': len(envelope.get('response', '')), 'envelope_bytes': len(text.encode('utf-8'))}
    if not path.exists():
        with path.open('x', encoding='utf-8') as f:
            json.dump(record, f, indent=2)


def run(batch_path, directory, model, data, roots):
    batch_path, directory, data = Path(batch_path), Path(directory), Path(data)
    with generation_lock(roots[0]):
        raw_batch = batch_path.read_bytes()
        batch = json.loads(raw_batch)
        words, maximum, candidate, wiki_meta = validate_batch(batch_path, data, batch)
        prompt = make_batch_prompt(words, maximum)
        initialize(directory, raw_batch, model, prompt)
        blocked = {k[0] for k in archived(data)} | {k[0] for k in pending_batches(data, batch['batch_id'], digest(raw_batch))} | {k[0] for k in local_requests(roots, directory)}
        if any(identity(word, '', '')[0] in blocked for word in words):
            raise ValueError('A batch headword is already archived, selected or requested')
        text = obtain(directory, prompt, model)
        envelope = json.loads(text)
        if envelope.get('status') != 'SUCCESS':
            raise ValueError('Generation failed; preserve the batch envelope')
        answer = envelope['response'].strip()
        if answer.startswith('```json') and answer.endswith('```'):
            answer = answer[7:-3].strip()
        parsed = json.loads(answer)
        skipped = excluded_headwords(data, batch['batch_id'])
        if skipped:
            # Only headwords recorded as excluded for this batch may be left out of the archive.
            if (not isinstance(parsed, list) or len(parsed) != len(words)
                    or [item.get('headword') if isinstance(item, dict) else None for item in parsed] != words):
                raise ValueError('Response must contain every headword exactly once')
            for word, item in zip(words, parsed):
                if identity(word, '', '')[0] not in skipped:
                    validate(word, item, maximum)
            results = parsed
        else:
            results = validate_response(words, parsed, maximum)
        envelope_name = batch['batch_id'] + '-batch-envelope.json'
        save_envelope(data/'runs'/envelope_name, text)
        context = {'batch':batch, 'raw_batch':raw_batch, 'candidate':candidate,
                   'wiki_meta':wiki_meta, 'model':model}
        records = []
        for position, (word, item) in enumerate(zip(words, results)):
            if identity(word, '', '')[0] in skipped:
                continue
            raw = json.dumps(item, ensure_ascii=False)
            response = (word.encode('utf-8').hex(), prompt, text, raw, validate(word, item, maximum))
            for record in make_records(word, response, context):
                del record['response_envelope_original']
                record['response_envelope_reference'] = envelope_name
                record['response_headword_index'] = position
                records.append(record)
        archive = data/'entries'/f"{batch['batch_id']}.jsonl"
        write_archive(archive, records)
        write_performance(data/'runs'/f"{batch['batch_id']}-batch-performance.json",
                          batch, model, prompt, text, envelope, len(records), directory/'batch.timing.json',
                          sum(identity(w, '', '')[0] in skipped for w in words))
        return archive
