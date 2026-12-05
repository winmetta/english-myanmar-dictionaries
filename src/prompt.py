"""Create a prompt to translate one explicitly specified English sense."""
import argparse
import json
from pathlib import Path


def make_prompt(headword, part_of_speech, english_sense):
    request = {'headword': headword, 'part_of_speech': part_of_speech,
               'english_sense': english_sense}
    return ("Draft one English-to-Burmese dictionary sense for learners speaking "
            "everyday American English. Translate ONLY the specified English meaning; "
            "do not add other senses. Use standard Myanmar Unicode. Do not copy or "
            "quote a dictionary. Prefer natural everyday Burmese where appropriate. "
            "Translate the full English sense description into a clear Burmese explanation, "
            "separate from the short Burmese headword translation. Preserve the meaning "
            "and do not introduce details. Explain register, context or restrictions "
            "in a concise English usage note; "
            "do not invent usage claims. If uncertain, set burmese_translation to null "
            "or burmese_sense to null as appropriate and explain uncertainty in usage_note. "
            "Do not provide pronunciation "
            "or examples. Return ONLY a JSON object containing the exact input fields "
            "headword, part_of_speech and english_sense, plus burmese_translation "
            "(string or null), burmese_sense (Burmese translation of english_sense, "
            "string or null), and usage_note (string).\n\nInput: "
            + json.dumps(request, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--headword', required=True)
    p.add_argument('--part-of-speech', required=True)
    p.add_argument('--english-sense', required=True)
    p.add_argument('--output', required=True, type=Path)
    a = p.parse_args()
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open('x', encoding='utf-8') as f:
        f.write(make_prompt(a.headword, a.part_of_speech, a.english_sense) + '\n')

if __name__ == '__main__':
    main()
