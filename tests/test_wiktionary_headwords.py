import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from src.wiktionary_headwords import extract


class WiktionaryHeadwordsTests(unittest.TestCase):
    def test_failed_metadata_write_cleans_up_new_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dump, output, meta = root/'dump.gz', root/'words.gz', root/'meta.json'
            with gzip.open(dump, 'wt', encoding='utf-8') as stream:
                stream.write(json.dumps({'lang_code':'en','word':'apple'})+'\n')
            original_open = Path.open
            def failing_open(path, *args, **kwargs):
                if path == meta:
                    raise OSError('metadata write failed')
                return original_open(path, *args, **kwargs)
            with patch.object(Path, 'open', failing_open):
                with self.assertRaisesRegex(OSError, 'metadata write failed'):
                    extract(dump, '2026-10-01', output, meta)
            self.assertFalse(output.exists())
            self.assertEqual(extract(dump, '2026-10-01', output, meta), 1)

    def test_extract_preserves_case_and_excludes_other_languages_and_definitions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dump, output, meta = root/'dump.gz', root/'words.gz', root/'meta.json'
            entries = [{'lang_code':'en','word':'Bank','glosses':['private definition']},
                       {'lang_code':'en','word':'bank'}, {'lang_code':'en','word':'bank'},
                       {'lang_code':'fr','word':'bonjour'}, {'lang_code':'en','word':''},
                       {'lang_code':'en','word':' '}]
            with gzip.open(dump, 'wt', encoding='utf-8') as stream:
                for entry in entries:
                    stream.write(json.dumps(entry)+'\n')
            self.assertEqual(extract(dump, '2026-10-01', output, meta), 2)
            with gzip.open(output, 'rt', encoding='utf-8') as stream:
                self.assertEqual([json.loads(line) for line in stream], ['Bank','bank'])
            self.assertEqual(json.loads(meta.read_text())['headword_count'], 2)
            with self.assertRaises(FileExistsError):
                extract(dump, '2026-10-01', output, meta)


if __name__ == '__main__':
    unittest.main()
