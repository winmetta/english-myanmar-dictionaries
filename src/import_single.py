"""Import one-sense Gemini JSON records into a new review database."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3
import unicodedata
from pathlib import Path
from src.run_manifest import verify_manifest
from src.prompt import make_prompt


def validate_response(expected, result):
    if not isinstance(result, dict):
        raise ValueError('Expected an object')
    for name in ('headword', 'part_of_speech', 'english_sense'):
        if result.get(name) != expected[name]:
            raise ValueError(f'Input mismatch: {name}')
    for name in ('burmese_translation', 'burmese_sense'):
        value = result.get(name, '')
        if value is not None and (not isinstance(value, str) or not value.strip() or
                                  not any('\u1000' <= c <= '\u109f' for c in value)):
            raise ValueError(f'Invalid Myanmar text: {name}')
    if not isinstance(result.get('usage_note'), str):
        raise ValueError('Invalid usage_note')
    if (result['burmese_translation'] is None or result['burmese_sense'] is None) and not result['usage_note'].strip():
        raise ValueError('Uncertainty requires a usage note')


def read_verified_response(directory, word, index, pos, sense):
    stem = f'{word.encode("utf-8").hex()}-{index}'
    raw = (directory / f'{stem}.json').read_bytes()
    result = json.loads(raw)
    validate_response({'headword':word,'part_of_speech':pos,'english_sense':sense}, result)
    envelope_raw = (directory / f'{stem}.envelope.json').read_bytes()
    envelope = json.loads(envelope_raw)
    text = envelope.get('response', '').strip()
    if text.startswith('```json') and text.endswith('```'):
        text = text[7:-3].strip()
    if envelope.get('status') != 'SUCCESS' or json.loads(text) != result:
        raise ValueError(f'Response differs from successful envelope: {word}/{index}')
    request = (directory / f'{stem}.request.txt').read_text(encoding='utf-8')
    expected = 'Answer directly with JSON. Do not use tools, create plans, read or change files. ' + make_prompt(word,pos,sense)
    if request != expected:
        raise ValueError(f'Request differs from expected input: {word}/{index}')
    return raw, result, request, envelope_raw, envelope['response']


def import_results(source, responses, model, output):
    source, responses, output = Path(source).resolve(), Path(responses), Path(output).resolve()
    verify_manifest(source, responses, model)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    with output.open('xb'):
        pass
    try:
        with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as old, closing(sqlite3.connect(output)) as db:
            old.backup(db)
            with db:
                db.execute('''CREATE TABLE IF NOT EXISTS sense_explanations (
                    headword TEXT NOT NULL, sense_index INTEGER NOT NULL,
                    burmese_sense TEXT, suggested_translation TEXT, usage_note TEXT NOT NULL,
                    response_sha256 TEXT NOT NULL, raw_response TEXT NOT NULL, model TEXT NOT NULL,
                    review_status TEXT NOT NULL, PRIMARY KEY(headword,sense_index),
                    FOREIGN KEY(headword,sense_index) REFERENCES entries(headword,sense_index))''')
                db.execute('''CREATE TABLE IF NOT EXISTS generation_runs (
                    source_sha256 TEXT NOT NULL, requested_model TEXT NOT NULL,
                    prompt_sha256 TEXT NOT NULL, imported_count INTEGER NOT NULL)''')
                db.execute('''CREATE TABLE IF NOT EXISTS generation_responses (
                    headword TEXT NOT NULL, sense_index INTEGER NOT NULL,
                    request_text TEXT NOT NULL, envelope_text TEXT NOT NULL,
                    envelope_sha256 TEXT NOT NULL, requested_model TEXT NOT NULL,
                    source_sha256 TEXT NOT NULL, original_answer_text TEXT NOT NULL,
                    original_answer_sha256 TEXT NOT NULL, PRIMARY KEY(headword,sense_index))''')
                imported = 0
                query = '''SELECT e.headword,e.sense_index,e.part_of_speech,e.english_sense
                    FROM entries e LEFT JOIN sense_explanations s
                    ON e.headword=s.headword AND e.sense_index=s.sense_index
                    WHERE s.headword IS NULL ORDER BY e.headword,e.sense_index'''
                for word, index, pos, sense in db.execute(query):
                    raw, result, request, envelope_raw, original_answer = read_verified_response(responses, word, index, pos, sense)
                    meaning = result['burmese_sense']
                    db.execute('INSERT INTO sense_explanations VALUES (?,?,?,?,?,?,?,?,?)',
                        (word,index,unicodedata.normalize('NFC',meaning) if meaning else None,
                         result['burmese_translation'],result['usage_note'],hashlib.sha256(raw).hexdigest(),
                         raw.decode('utf-8'),model,'unreviewed'))
                    db.execute('INSERT INTO generation_responses VALUES (?,?,?,?,?,?,?,?,?)',
                        (word,index,request,envelope_raw.decode('utf-8'),
                         hashlib.sha256(envelope_raw).hexdigest(),model,digest,original_answer,
                         hashlib.sha256(original_answer.encode('utf-8')).hexdigest()))
                    imported += 1
                manifest = verify_manifest(source, responses, model)
                db.execute('INSERT INTO generation_runs VALUES (?,?,?,?)',
                           (digest, model, manifest['prompt_sha256'], imported))
                db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)', ('explanation_source_sha256',digest))
                db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)', ('requested_english_variety','en-US; model output not independently verified'))
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--responses', type=Path, required=True)
    p.add_argument('--model', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    import_results(a.source, a.responses, a.model, a.output)

if __name__ == '__main__':
    main()
