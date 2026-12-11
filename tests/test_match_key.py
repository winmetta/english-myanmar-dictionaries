import json
import unittest
from pathlib import Path

from src.match_key import match_key, stem_of

VECTORS = Path(__file__).parent / 'vectors' / 'match-key.json'


class MatchKeyTest(unittest.TestCase):
    def test_vectors_shared_with_the_page(self):
        # The same file is checked by the page's TypeScript key (winmetta-platform), so the two never drift.
        vectors = json.loads(VECTORS.read_text(encoding='utf-8'))
        self.assertGreater(len(vectors), 50)
        for vector in vectors:
            with self.subTest(vector['input']):
                self.assertEqual(match_key(vector['input']), vector['key'])

    def test_spaces_zero_width_and_the_two_u_letters_do_not_matter(self):
        self.assertEqual(match_key('ကျောင်း များ'), match_key('ကျောင်းများ'))
        self.assertEqual(match_key('ဥပဒေ'), match_key('ဉပဒေ'))
        self.assertEqual(match_key('ကျော​င်း'), match_key('ကျောင်း'))

    def test_digit_zero_is_not_the_letter_wa(self):
        self.assertNotEqual(match_key('၀'), match_key('ဝ'))

    def test_stem_drops_one_particle_and_keeps_a_short_word(self):
        self.assertEqual(stem_of('ပြေးသည်'), 'ပြေး')
        self.assertEqual(stem_of('ကျောင်းများ'), 'ကျောင်း')
        self.assertEqual(stem_of('ပြေး'), 'ပြေး')
        self.assertEqual(stem_of('အများ'), 'အများ')  # only one code point would be left
        self.assertEqual(stem_of('ခြင်း'), 'ခြင်း')


if __name__ == '__main__':
    unittest.main()
