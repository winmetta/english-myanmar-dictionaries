"""Package a local review database and checksums for a future release."""
import argparse
from contextlib import closing
import hashlib
import json
import shutil
import sqlite3
import subprocess
from pathlib import Path


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def package(database, directory):
    database, directory = Path(database).resolve(), Path(directory).resolve()
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('Database integrity check failed')
        metadata = dict(db.execute('SELECT key,value FROM meta'))
        count = db.execute('SELECT count(*) FROM entries').fetchone()[0]
        explanations = db.execute('SELECT count(*) FROM sense_explanations').fetchone()[0]
    directory.mkdir(parents=True, exist_ok=False)
    archive = directory / 'english-myanmar-pilot.db.zst'
    subprocess.run(['zstd','-19','--no-progress','-o',str(archive),str(database)], check=True)
    manifest = {'format':'english-myanmar-pilot-v1', 'database_sha256':digest(database),
                'archive':archive.name,'archive_sha256':digest(archive), 'entries':count,
                'explanations':explanations,'review_status':'unreviewed; AI-generated',
                'data_license':'CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)', 'metadata':metadata}
    (directory/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (directory/'RELEASE_NOTES.md').write_text('''# English–Myanmar dictionary data: release candidate

This data is AI-generated and unreviewed. It has not been checked by a Burmese
reader and is not a verified dictionary.
The input headwords were selected from English Wiktionary via Wiktextract / Kaikki;
entry-specific attribution and source metadata are retained in the database.
Human review is a separate process; each record's review status says whether it
has been reviewed. The copyright status of AI-generated text differs between
countries; users must work out the rules that apply to them.
The data is licensed under CC BY-SA 4.0; see LICENSE-DATA.md for the license and
suggested attribution.
See manifest.json and SHA256SUMS for counts and integrity information.
''',encoding='utf-8')
    shutil.copyfile(Path(__file__).resolve().parent.parent/'LICENSE-DATA.md', directory/'LICENSE-DATA.md')
    (directory/'SHA256SUMS').write_text(''.join(f'{digest(directory/name)}  {name}\n' for name in (archive.name,'manifest.json','RELEASE_NOTES.md','LICENSE-DATA.md')),encoding='utf-8')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    package(a.database,a.output)

if __name__ == '__main__': main()
