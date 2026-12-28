import unittest
from unittest.mock import patch

from frontend.app import app
from src import card_lists
from src import mtg_set_checker as checker
from src.matching import best_matches

CATALOGS = {
    'card-types': ['Creature', 'Land'],
    'creature-types': ['Elf', 'Time Lord', 'Elemental'],
    'spell-types': ['Elemental'],
    'card-names': ['Jötun Grunt', 'Elvish Mystic', '"Lifetime" Pass Holder', 'Mystic Elf', "Gaea's Cradle"],
}


class CardListsTest(unittest.TestCase):
    def test_downloads(self):
        with patch.object(checker, '_request', side_effect=lambda url, _: {'data': CATALOGS.get(url.split('/')[-1], [])}):
            types, names = card_lists._download_types({}), card_lists._download_names({})
        self.assertEqual(types['elemental'], ['creature', 'spell'])
        self.assertNotIn('"Lifetime" Pass Holder', names)

        client = app.test_client()
        with patch.object(card_lists._types, 'data', types), patch.object(card_lists._names, 'data', names):
            self.assertEqual(client.get('/types/search?q=el').json, [
                {'name': 'elemental', 'kind': 'creature, spell'}, {'name': 'elf', 'kind': 'creature'}])
            self.assertEqual(client.get('/names/search?q=mystic').json, [{'name': 'Mystic Elf'}, {'name': 'Elvish Mystic'}])

    def test_matching(self):
        names = CATALOGS['card-names']
        for text in ['jotun', 'JÖTUN G', 'jotun-g']:
            self.assertEqual(best_matches(text, names), ['Jötun Grunt'])
        self.assertEqual(best_matches('gaeas ', names), ["Gaea's Cradle"])
        self.assertEqual(best_matches("gaea's c", names), ["Gaea's Cradle"])
        self.assertEqual(best_matches('gaea ', names), [])


if __name__ == '__main__':
    unittest.main()
