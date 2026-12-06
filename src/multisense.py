"""Prompt and validate one headword's generated everyday senses."""
import json
from src.import_single import validate_response
from src.progress import fields


def make_prompt(headword, max_senses=3):
    if not isinstance(headword, str) or not headword.strip():
        raise ValueError('A headword is required')
    if not isinstance(max_senses, int) or isinstance(max_senses, bool) or not 1 <= max_senses <= 5:
        raise ValueError('max_senses must be between 1 and 5')
    return ('Draft distinct common everyday American English senses for the given headword. '
            'Return one to the requested maximum number of senses, omitting uncommon or redundant meanings. '
            'For each sense give part_of_speech, a concise english_sense, a natural short '
            'burmese_translation, a Burmese explanation of that English sense as burmese_sense, '
            'and an English usage_note. Use standard Myanmar Unicode. Do not copy a dictionary, '
            'invent pronunciation or examples, or assert uncertain usage. If uncertain, use null '
            'for the Burmese translation or explanation and explain in usage_note. '
            'Return only JSON: an object with headword and a senses array.\n\nInput: '
            + json.dumps({'headword':headword, 'max_senses':max_senses}, ensure_ascii=False))


def validate_sense(headword, sense, seen):
    if not isinstance(sense, dict):
        raise ValueError('Sense must be an object')
    required = {'part_of_speech', 'english_sense', 'burmese_translation', 'burmese_sense', 'usage_note'}
    if not required.issubset(sense):
        raise ValueError('Sense is missing required fields')
    for name in ('part_of_speech', 'english_sense'):
        if not isinstance(sense.get(name), str) or not sense[name].strip():
            raise ValueError(f'Missing {name}')
    expected = {'headword':headword, 'part_of_speech':sense['part_of_speech'],
                'english_sense':sense['english_sense']}
    validate_response(expected, {**sense, 'headword':headword})
    key = fields(expected)
    if key in seen:
        raise ValueError('Duplicate sense in response')
    seen.add(key)


def validate(headword, result, max_senses=3):
    make_prompt(headword, max_senses)
    if not isinstance(result, dict) or result.get('headword') != headword:
        raise ValueError('Response headword mismatch')
    senses = result.get('senses')
    if not isinstance(senses, list) or not 1 <= len(senses) <= max_senses:
        raise ValueError('Invalid number of senses')
    seen = set()
    for sense in senses:
        validate_sense(headword, sense, seen)
    return senses
