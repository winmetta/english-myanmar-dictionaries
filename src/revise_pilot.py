"""Create a separate editorial review copy of the first Gemini pilot."""
import argparse
from contextlib import closing
import hashlib
import sqlite3
from pathlib import Path

# Each original sense remains identifiable by its original (headword, index).
REVISIONS = {
    ('hello', 0): ('a greeting when meeting someone', None,
        'A recognizable greeting; its use in everyday conversation varies. Use a separate phone greeting.'),
    ('good', 2): ('well-behaved or sensible', None,
        'More specific than all meanings of polite, kind, or morally good.'),
    ('day', 0): (None, None,
        'Often used in day-counting expressions; a calendar day may also be expressed with နေ့.'),
    ('book', 1): (None, None,
        'Can suggest advance registration; wording for reserving a room, ticket or seat depends on context. Needs speaker review.'),
    ('work', 2): ('to be effective or work out', None,
        'This may describe a method working out; do not generalize to a machine operating. Needs speaker review.'),
    ('bank', 1): ('the sloping land at the edge of a river', None,
        'This term can imply a bank or embankment; check the word used for a lake shore.'),
    ('thank', 0): (None, None,
        'This describes expressing thanks; the conversational phrase is ကျေးဇူးတင်ပါတယ်.'),
    ('please', 0): (None, None,
        'A formal or written polite request; spoken requests use context-dependent politeness.'),
    ('yes', 0): (None, None,
        'A polite affirmative; response choice depends on the question and relationship.'),
    ('no', 0): ('used to negate or disagree with a statement', None,
        'Not a universal refusal; the appropriate negative depends on the question.'),
    ('no', 1): (None, None,
        'This is a descriptive form meaning absent or nonexistent; translate full phrases in context.'),
    ('where', 0): ('at or in what place', None,
        'For movement to a place, a different form such as ဘယ်ကို may be needed.'),
}


def revise(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    with source.open('rb') as f:
        checksum = hashlib.file_digest(f, 'sha256').hexdigest()
    with output.open('xb'):
        pass
    try:
        with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as old, closing(sqlite3.connect(output)) as db:
            old.backup(db)
            with db:
                db.execute('ALTER TABLE entries ADD COLUMN original_english_sense TEXT')
                db.execute('ALTER TABLE entries ADD COLUMN usage_note TEXT')
                db.execute('UPDATE entries SET original_english_sense = english_sense')
                for (word, index), (sense, translation, note) in REVISIONS.items():
                    cursor = db.execute('''UPDATE entries SET english_sense=coalesce(?,english_sense),
                        burmese_translation=coalesce(?,burmese_translation), usage_note=?, review_status=?
                        WHERE headword=? AND sense_index=?''',
                        (sense, translation, note, 'editorial_draft_needs_native_review', word, index))
                    if cursor.rowcount != 1:
                        raise ValueError(f'Missing original sense: {word}/{index}')
                additions = [
                    ('hello', 1, 'interjection', 'a greeting used when answering the phone',
                     'ဟယ်လို', 'A common phone greeting; confirm spelling and register with a speaker.'),
                    ('where', 1, 'adverb', 'to what place or destination',
                     'ဘယ်ကို', 'Used for direction or destination, rather than location.'),
                ]
                for word, index, pos, meaning, translation, note in additions:
                    db.execute('''INSERT INTO entries
                        (headword,sense_index,part_of_speech,english_sense,burmese_translation,
                         original_translation,review_status,original_english_sense,usage_note)
                        VALUES (?,?,?,?,?,?,?,?,?)''', (word,index,pos,meaning,translation,'',
                           'editorial_addition_needs_native_review',None,note))
                db.execute("INSERT INTO meta VALUES (?,?)", ('original_database_sha256', checksum))
                db.execute("INSERT INTO meta VALUES (?,?)", ('revision', 'Editorial review draft; not native-speaker verified'))
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    revise(a.source, a.output)

if __name__ == '__main__':
    main()
