import os
import tempfile
import unittest
from unittest.mock import patch

from src import keywords
from src import mtg_set_checker as checker

CATALOGS = {
    'keyword-abilities': ['Flying', 'First strike', 'Double strike', 'Jump-start', 'Menace'],
    'keyword-actions': ['Scry', 'Cast'],
    'ability-words': ['Landfall', "Council's dilemma"],
}


class KeywordsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        for patcher in [
            patch.object(keywords._record, 'path', os.path.join(folder.name, 'keywords.json')),
            patch.object(keywords._record, 'data', None),
            patch.object(keywords._record, 'check_after', 0.0),
            patch.object(checker, '_request', side_effect=lambda url, headers: {'data': CATALOGS[url.split('/')[-1]]}),
            patch.object(checker, 'keyword_exists', return_value=False),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_record(self):
        self.assertEqual(keywords.load({}), [
            "council's dilemma", 'double strike', 'first strike', 'flying', 'jump-start', 'landfall', 'menace', 'scry'])
        for name in ['Flying', 'first-strike', 'firststrike', 'jump start', 'Councils Dilemma']:
            self.assertTrue(keywords.exists(name, {}), name)
        self.assertFalse(keywords.exists('cast', {}))
        self.assertEqual(checker._request.call_count, 3)

    def test_closest(self):
        for typo, keyword in [('flyign', 'flying'), ('firststrik', 'first strike'), ('Menance', 'menace'), ('zzz', None)]:
            self.assertEqual(keywords.closest(typo, {}), keyword)

    def test_search(self):
        def names(text):
            return [keyword['name'] for keyword in keywords.search(text, {})]

        self.assertEqual(names('f'), ['first strike', 'flying'])
        self.assertEqual(names('strike'), ['double strike', 'first strike'])
        self.assertEqual(names('First-S'), ['first strike'])
        self.assertEqual(names('fall'), ['landfall'])
        self.assertEqual(names('!'), [])


class KeywordExistsTest(unittest.TestCase):
    def test_unknown_keywords_are_told_by_the_warning(self):
        checker._cache.clear()
        warning = 'Invalid expression “keyword:"zzz"” was ignored. Unknown keyword “zzz”'
        for name, warnings, exists in [('zzz', [warning], False), ('friends forever', None, True)]:
            with patch.object(checker, '_request', return_value={'data': [], 'warnings': warnings}):
                self.assertEqual(checker.keyword_exists(name, {}), exists)


if __name__ == '__main__':
    unittest.main()
