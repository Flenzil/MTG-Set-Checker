import unittest
from unittest.mock import patch

from src import mtg_set_checker as checker


class Response:
    headers = {}

    def __init__(self, status_code, data):
        self.status_code = status_code
        self.data = data

    def json(self):
        return self.data


def card(name):
    return {'name': name, 'set': 'x', 'scryfall_uri': '', 'image_uris': {'normal': ''}}


class SearchTest(unittest.TestCase):
    def setUp(self):
        checker._cache.clear()
        interval = patch.object(checker, 'REQUEST_INTERVAL', 0)
        interval.start()
        self.addCleanup(interval.stop)

    def search(self, *responses):
        with patch.object(checker.requests, 'get', side_effect=responses):
            return checker.get_deck_cards({'type': 'elf'}, ['x'], {})

    def test_collects_every_page(self):
        result = self.search(
            Response(200, {'data': [card('A')], 'next_page': 'https://next', 'warnings': ['Bad term']}),
            Response(200, {'data': [card('B')]}),
        )
        self.assertEqual([c['name'] for c in result['cards']], ['A', 'B'])
        self.assertEqual(result['warnings'], ['Bad term'])

    def test_no_matches_keeps_warnings(self):
        result = self.search(Response(404, {'object': 'error', 'warnings': ['Bad term']}))
        self.assertEqual(result, {'cards': [], 'warnings': ['Bad term']})

    def test_tags(self):
        deck = {'otag': ['mill', 'typal-elf'], 'exclude': {'otag': 'mill'}}
        self.assertEqual(checker.find_terms(deck, 'otag'), ['mill', 'typal-elf'])
        self.assertEqual(checker.find_terms('id:g (function:"ramp" or otag:"typal elf")', 'otag'), ['ramp', 'typal elf'])

        with patch.object(checker.requests, 'get', side_effect=[
            Response(200, {'data': [card('A')]}), Response(404, {'object': 'error'}),
        ]):
            self.assertTrue(checker.tag_exists('otag', 'mill', {}))
            self.assertFalse(checker.tag_exists('otag', 'mlil', {}))
            self.assertFalse(checker.tag_exists('otag', 'mlil', {}))  # cached

    def test_matches_from_all_sets(self):
        with patch.object(checker.requests, 'get', side_effect=[
            Response(200, {'data': [card('A')], 'total_cards': 2, 'has_more': True}),
            Response(200, {'data': [card('B')], 'total_cards': 2, 'has_more': False}),
            Response(200, {'data': [card('B')], 'total_cards': 2}),
        ]) as get:
            pages = [checker.get_matches({'type': 'elf'}, 'edhrec', page, {}) for page in (1, 2, 1)]  # the last is cached
            checker.get_matches({'type': 'elf'}, 'released', 1, {})
        self.assertEqual([(p['cards'][0]['name'], p['total'], p['more']) for p in pages],
                         [('A', 2, True), ('B', 2, False), ('A', 2, True)])
        queries = [call.kwargs['params'] for call in get.call_args_list]
        self.assertEqual([q['page'] for q in queries], [1, 2, 1])
        self.assertNotIn('set:', queries[0]['q'])
        self.assertEqual(['not:reprint' in q['q'] for q in queries], [False, False, True])
        self.assertEqual(checker.get_matches({'archidekt': 12}, 'edhrec', 1, {})['cards'], [])

    def test_deck_without_rules_does_not_search(self):
        self.assertEqual(checker.get_deck_cards({'archidekt': 12}, ['x'], {})['cards'], [])

    def test_bad_query_is_an_error(self):
        with self.assertRaisesRegex(checker.ScryfallError, 'Unclosed'):
            self.search(Response(400, {'object': 'error', 'details': 'Unclosed'}))


if __name__ == '__main__':
    unittest.main()
