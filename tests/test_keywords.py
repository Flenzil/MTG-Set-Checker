import os
import tempfile
import unittest
from unittest.mock import patch

from frontend.app import app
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
        self.assertEqual(names('land-'), [])
        for text in ['first ', 'first-', 'First-S']:
            self.assertEqual(names(text), ['first strike'])
        self.assertEqual(names('jump-'), ['jump-start'])
        self.assertEqual(names('!'), [])

    def test_descriptions(self):
        client = app.test_client()
        self.assertEqual(client.get('/keywords/search?q=scry').json, [{
            'name': 'scry', 'description': 'Look at the top cards of your library, and put any of them on the bottom.'}])
        keywords._record.data = ['brand new']
        self.assertEqual(keywords.search('brand', {}), [{'name': 'brand new', 'description': ''}])

    def test_misspelled_keywords_are_flagged(self):
        deck = {'keyword': ['flying', 'flyign'], 'oracle': 'flyign', 'any': [{'kw': 'first-strike'}]}
        scryfall = ['Invalid expression “keyword:flyign” was ignored. Unknown keyword “flyign”', 'Other']
        client = app.test_client()
        with (
            patch.object(checker, 'load_decks', return_value={'Deck': deck}),
            patch.object(checker, 'get_deck_cards', return_value={'cards': [], 'warnings': scryfall}),
        ):
            results = client.get('/deck?name=Deck&set=x').json
        self.assertEqual(results['warnings'], ['Other'])
        self.assertEqual(results['misspelled'], [{
            'field': 'keyword', 'text': 'flyign', 'suggestion': 'flying',
            'message': 'There is no keyword "flyign". Did you mean "flying"?'}])

    def test_fix_only_changes_keywords(self):
        for before, after in [
            ('keyword: [scry, menance] # menance\n  oracle: menance', 'keyword: [scry, menace] # menance\n  oracle: menance'),
            ('any:\n    - kw: "menance"\n    - name: menance', 'any:\n    - kw: "menace"\n    - name: menance'),
            ('search: o:menance kw:menance -keyword:"menance"', 'search: o:menance kw:menace -keyword:menace'),
            ("append: 'kw:firststrik o:x'", """append: 'kw:"first strike" o:x'"""),
            ('append: "kw:firststrik o:x"', r'append: "kw:\"first strike\" o:x"'),
            ("keyword: 'councils dilemm'", "keyword: 'council''s dilemma'"),
            ('search: >-\n    o:x\n    kw:menance', 'search: >-\n    o:x\n    kw:menace'),
        ]:
            with self.subTest(before):
                path = os.path.join(self.folder, 'decks.yaml')
                with open(path, 'w') as f:
                    f.write(f'menance:\n  {before}\n\nOther: kw:menance\n')
                with patch.object(checker, 'DECKS_FILE', path):
                    typo = checker.find_terms(checker.load_decks()['menance'], 'keyword')
                    typo = next(text for text in typo if not keywords.exists(text, {}))
                    response = app.test_client().post(
                        '/decks/fix-spelling', data={'name': 'menance', 'field': 'keyword', 'text': typo})
                self.assertEqual(response.status_code, 200, response.json)
                with open(path) as f:
                    self.assertEqual(f.read(), f'menance:\n  {after}\n\nOther: kw:menance\n')


class KeywordExistsTest(unittest.TestCase):
    def test_unknown_keywords_are_told_by_the_warning(self):
        checker._cache.clear()
        warning = 'Invalid expression “keyword:"zzz"” was ignored. Unknown keyword “zzz”'
        for name, warnings, exists in [('zzz', [warning], False), ('friends forever', None, True)]:
            with patch.object(checker, '_request', return_value={'data': [], 'warnings': warnings}):
                self.assertEqual(checker.keyword_exists(name, {}), exists)


if __name__ == '__main__':
    unittest.main()
