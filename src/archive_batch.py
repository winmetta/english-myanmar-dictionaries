"""Archive imported batch responses as source JSONL, retaining original provenance."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3
from pathlib import Path
from src.build_dictionary import validate_envelope, validate_editorial, validate_identity


def archive(database, output):
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        input_metadata = dict(db.execute("SELECT key,value FROM meta WHERE key != 'explanation_source_sha256'"))
        rows = db.execute('''SELECT e.*, s.burmese_sense, s.suggested_translation,
            s.response_sha256, s.raw_response, s.model, s.review_status AS explanation_review_status,
            s.usage_note AS explanation_usage_note,
            r.request_text, r.envelope_text, r.envelope_sha256, r.source_sha256
            FROM entries e JOIN sense_explanations s USING(headword,sense_index)
            JOIN generation_responses r USING(headword,sense_index)
            ORDER BY e.headword,e.sense_index''').fetchall()
        total = db.execute('SELECT count(*) FROM entries').fetchone()[0]
        if not rows or len(rows) != total:
            raise ValueError('Every entry must have an imported response and provenance')
    records = []
    for row in rows:
        word, index = row['headword'], row['sense_index']
        result = json.loads(row['raw_response'])
        entry_columns = row.keys()
        translation = row['burmese_translation'] if 'burmese_translation' in entry_columns else row['suggested_translation']
        record = {'id': f'{word.encode("utf-8").hex()}-{index}',
            'entry': {'headword': word, 'sense_index': index,
                'part_of_speech': row['part_of_speech'], 'english_sense': row['english_sense'],
                'burmese_translation': translation,
                'original_translation': row['original_translation'] if 'original_translation' in entry_columns else result['burmese_translation'],
                'review_status': row['review_status'] if 'review_status' in entry_columns else row['explanation_review_status'],
                'original_english_sense': row['original_english_sense'] if 'original_english_sense' in entry_columns else row['english_sense'],
                'usage_note': row['usage_note'] if 'usage_note' in entry_columns else None},
            'explanation': {'headword': word, 'sense_index': index,
                'burmese_sense': row['burmese_sense'], 'suggested_translation': row['suggested_translation'],
                'usage_note': row['explanation_usage_note'], 'response_sha256': row['response_sha256'],
                'raw_response': row['raw_response'], 'model': row['model'],
                'review_status': row['explanation_review_status']},
            'request': {'capture': 'captured verbatim', 'prompt': row['request_text'],
                'requested_model': row['model'], 'source_sha256': row['source_sha256'],
                'input_metadata': input_metadata},
            'response_envelope_original': row['envelope_text'],
            'response_envelope_sha256': row['envelope_sha256']}
        if hashlib.sha256(row['envelope_text'].encode()).hexdigest() != row['envelope_sha256']:
            raise ValueError(f'Envelope checksum mismatch: {word}/{index}')
        validate_identity(record, {word}, set(), index)
        validate_editorial(record, validate_envelope(record, index), index)
        records.append(record)
    output = Path(output)
    with output.open('x', encoding='utf-8') as stream:
        try:
            for record in records:
                stream.write(json.dumps(record, ensure_ascii=False) + '\n')
            stream.flush()
        except BaseException:
            output.unlink(missing_ok=True)
            raise
    return len(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(f'Archived {archive(args.database, args.output)} senses')


if __name__ == '__main__':
    main()
