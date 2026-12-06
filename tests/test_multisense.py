import unittest
from src.multisense import make_prompt, validate


class MultiSenseTests(unittest.TestCase):
    def test_validates_distinct_senses(self):
        sense = {'part_of_speech':'noun', 'english_sense':'a financial institution',
                 'burmese_translation':'\u101b\u1031', 'burmese_sense':'\u101b\u1031', 'usage_note':''}
        result = {'headword':'bank', 'senses':[sense, {**sense, 'english_sense':'land beside a river'}]}
        self.assertEqual(len(validate('bank', result)), 2)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            validate('bank', {'headword':'bank', 'senses':[sense,sense]})
        with self.assertRaisesRegex(ValueError, 'headword'):
            validate('other', result)
        with self.assertRaises(ValueError):
            validate('bank', {'headword':'bank', 'senses':[sense]*4})
        with self.assertRaisesRegex(ValueError, 'missing required fields'):
            validate('bank', {'headword':'bank', 'senses':[{k:v for k,v in sense.items() if k != 'burmese_sense'}]})
        self.assertIn('Input:', make_prompt('bank'))


if __name__ == '__main__':
    unittest.main()
