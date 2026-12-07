"""Export the complete local review database to a UTF-8 JSON document."""
import argparse
from contextlib import closing
import json
import sqlite3
from pathlib import Path


def export(database, output):
    database, output = Path(database).resolve(), Path(output).resolve()
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        document = {'format': 'english-myanmar-review-v1',
                    'meta': dict(db.execute('SELECT key,value FROM meta'))}
        for table, order in [('headwords', 'headword'), ('entries', 'headword, sense_index'),
                             ('sense_explanations', 'headword, sense_index')]:
            document[table] = [dict(row) for row in db.execute(f'SELECT * FROM {table} ORDER BY {order}')]
        for table in ('generation_runs', 'generation_responses', 'source_provenance',
                      'source_provenance_records', 'response_envelopes'):
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                document[table] = [dict(row) for row in db.execute(f'SELECT * FROM {table} ORDER BY rowid')]
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        try:
            json.dump(document, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        except BaseException:
            stream.close()
            output.unlink(missing_ok=True)
            raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    export(a.database, a.output)

if __name__ == '__main__':
    main()
