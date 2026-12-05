"""Generate one Gemini response per pilot sense; resume without replacing files."""
import argparse
from contextlib import closing
import json
import sqlite3
import subprocess
from pathlib import Path
from src.import_single import validate_response
from src.prompt import make_prompt
from src.run_manifest import initialize_manifest


def run(source, directory, model):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    initialize_manifest(source, directory, model)
    with closing(sqlite3.connect(Path(source).resolve().as_uri() + '?mode=ro',uri=True)) as db:
        has_explanations = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sense_explanations'").fetchone()
        if has_explanations:
            query = '''SELECT e.headword,e.sense_index,e.part_of_speech,e.english_sense
                FROM entries e LEFT JOIN sense_explanations s
                ON e.headword=s.headword AND e.sense_index=s.sense_index
                WHERE s.headword IS NULL ORDER BY e.headword,e.sense_index'''
        else:
            query = 'SELECT headword,sense_index,part_of_speech,english_sense FROM entries ORDER BY headword,sense_index'
        rows = list(db.execute(query))
    for number, (word, index, pos, sense) in enumerate(rows, 1):
        stem = f'{word.encode("utf-8").hex()}-{index}'
        result_file = directory / f'{stem}.json'
        if result_file.exists():
            validate_response({'headword':word,'part_of_speech':pos,'english_sense':sense}, json.loads(result_file.read_text(encoding='utf-8')))
            print(f'{number}/{len(rows)} already completed: {word}/{index}',flush=True)
            continue
        envelope_file = directory / f'{stem}.envelope.json'
        if envelope_file.exists():
            envelope = json.loads(envelope_file.read_text(encoding='utf-8'))
        else:
            prompt = make_prompt(word,pos,sense)
            request = 'Answer directly with JSON. Do not use tools, create plans, read or change files. ' + prompt
            request_file = directory / f'{stem}.request.txt'
            if request_file.exists():
                if request_file.read_text(encoding='utf-8') != request:
                    raise ValueError(f'Request differs for {word}/{index}')
            else:
                with request_file.open('x',encoding='utf-8') as f:
                    f.write(request)
            process_file = directory / f'{stem}.process.json'
            if process_file.exists():
                process = json.loads(process_file.read_text(encoding='utf-8'))
            else:
                command = ['agy','--model',model,'--output-format','json','--print',request]
                run_result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8',check=False, timeout=180)
                process = {'returncode':run_result.returncode, 'stdout':run_result.stdout}
                with process_file.open('x',encoding='utf-8') as f:
                    json.dump(process,f,ensure_ascii=False)
            if process['returncode'] != 0:
                raise ValueError(f'CLI failed for {word}/{index}; saved process output')
            envelope = json.loads(process['stdout'])
            with envelope_file.open('x',encoding='utf-8') as f:
                json.dump(envelope,f,ensure_ascii=False,indent=2)
        if envelope.get('status') != 'SUCCESS':
            raise ValueError(f'Generation failed for {word}/{index}')
        text = envelope['response'].strip()
        if text.startswith('```json') and text.endswith('```'):
            text = text[7:-3].strip()
        result = json.loads(text)
        validate_response({'headword':word,'part_of_speech':pos,'english_sense':sense},result)
        with result_file.open('x',encoding='utf-8') as f:
            json.dump(result,f,ensure_ascii=False,indent=2)
            f.write('\n')
        print(f'{number}/{len(rows)} completed: {word}/{index}',flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',required=True,type=Path)
    p.add_argument('--responses',required=True,type=Path)
    p.add_argument('--model',required=True)
    a=p.parse_args()
    run(a.source,a.responses,a.model)

if __name__ == '__main__': main()
