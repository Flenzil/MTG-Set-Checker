import os
import tempfile
import unittest
from unittest.mock import patch

import requests

from frontend.app import app
from src import archidekt, config
from src import mtg_set_checker as checker


class Response:
    def __init__(self, data, status_code=200):
        self.data = data
        self.status_code = status_code

    def json(self):
        return self.data


def card(name, colours, *categories, **details):
    return {'categories': list(categories), 'card': {'oracleCard': {'name': name, 'colorIdentity': colours}}, **details}


class ArchidektTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, 'decks.yaml')
        with open(self.path, 'w') as f:
            f.write('Elves:\n  archidekt: 1\n  type: elf\n\nGornog, the Red Reaper:\n  type: warrior  # angry\n')
        archidekt._cache.clear()
        for patcher in [
            patch.object(checker, 'DECKS_FILE', self.path),
            patch.object(config, 'CONFIG_FILE', os.path.join(folder.name, 'config.yaml')),
            patch.object(archidekt, 'REQUEST_INTERVAL', 0),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = app.test_client()

    def replies(self, *replies):
        return patch.object(archidekt.requests, 'get', side_effect=replies)

    def test_find_decks_reads_every_page(self):
        with self.replies(
            Response({'count': 2, 'next': 'x', 'results': [{'id': 1, 'name': 'A'}]}),
            Response({'count': 2, 'next': None, 'results': [{'id': 2, 'name': 'B'}]}),
        ):
            self.assertEqual([d['id'] for d in archidekt.find_decks('me', {})], [1, 2])

    def test_failures_are_reported(self):
        for reply in [Response({'count': -1, 'results': []}), Response({}), Response({}, 500), requests.ConnectionError()]:
            with self.subTest(reply), self.replies(reply), self.assertRaises(archidekt.ArchidektError):
                archidekt._cache.clear()
                archidekt.find_decks('me', {})

    def test_guess_matches(self):
        names = ['Six', 'Gornog, the Red Reaper']
        self.assertEqual(
            archidekt.guess_matches(['Gornog Warriors!', 'Sixth sense', 'gornog the red reaper'], names),
            {'gornog the red reaper': names[1]},
        )
        self.assertEqual(archidekt.guess_matches(['Gornog Warriors!'], names), {'Gornog Warriors!': names[1]})

    def test_username_is_remembered_once_it_works(self):
        with self.replies(Response({'count': -1, 'results': []})):
            self.assertEqual(self.client.post('/archidekt', data={'username': 'nope'}).status_code, 400)
        self.assertEqual(config.load(), {})

        with self.replies(Response({'count': 2, 'results': [{'id': 1, 'name': 'A'}, {'id': 2, 'name': 'Gornog'}]})):
            page = self.client.post('/archidekt', data={'username': 'me'}, follow_redirects=True).text
        self.assertEqual(config.load(), {'archidekt_user': 'me'})
        self.assertIn('Linked to <a href="/decks/edit?name=Elves">', page)
        self.assertIn('<option selected>Gornog, the Red Reaper</option>', page)

    def test_link_several(self):
        with open(self.path, 'a') as f:
            f.write('\n# plain\nWalls: t:wall\n')
        self.client.post('/archidekt/link', data={'link-2': 'Gornog, the Red Reaper', 'link-3': 'Walls', 'link-4': ''})
        with open(self.path) as f:
            self.assertTrue(f.read().endswith(
                'Reaper:\n  archidekt: 2\n  type: warrior  # angry\n\n# plain\nWalls:\n  search: t:wall\n  archidekt: 3\n'))

    def test_link_is_all_or_nothing(self):
        with open(self.path) as f:
            before = f.read()
        for second in ['Gone', 'Gornog, the Red Reaper']:
            response = self.client.post('/archidekt/link', data={'link-2': 'Gornog, the Red Reaper', 'link-3': second})
            self.assertEqual(response.status_code, 400)
        with open(self.path) as f:
            self.assertEqual(f.read(), before)

    def test_results_link_to_archidekt(self):
        sets = [{'name': 'X', 'code': 'x', 'icon': '', 'type': 'core', 'released': ''}]
        with patch.object(checker, 'get_sets', return_value=sets):
            page = self.client.get('/?set=x').text
        self.assertEqual(page.count('https://archidekt.com/decks/'), 2)  # by its name, and by the selected cards
        self.assertIn('https://archidekt.com/decks/1"', page)

    def test_choosing_decks_to_check(self):
        sets = [{'name': 'X', 'code': 'x', 'icon': '', 'type': 'core', 'released': ''}]
        with patch.object(checker, 'get_sets', return_value=sets):
            for query, checked in [('', 2), ('&deck=Elves', 1), ('&deck=Elves&deck=Gone', 1), ('&deck=Gone', 2)]:
                with self.subTest(query):
                    page = self.client.get(f'/?set=x{query}').text
                    self.assertEqual(page.count('<details class="deck"'), checked)
                    self.assertEqual(page.count('name="deck"'), 2)  # they can all still be chosen

    def test_cards_in_deck(self):
        deck = {
            'name': 'Elves',
            'categories': [{'name': 'Ramp', 'includedInDeck': True}, {'name': 'Maybeboard', 'includedInDeck': False}],
            'cards': [
                card('Front // Back', [], 'Ramp'),
                card('Maybe', [], 'Maybeboard'),
                card('Both', [], 'Maybeboard'), card('Both', [], 'Ramp'),
                card('Uncategorised', []),
                card('Removed', [], 'Ramp', deletedAt='2026-01-01'),
            ],
        }
        with self.replies(Response(deck)):
            response = self.client.get('/archidekt/cards?name=Elves')
        self.assertEqual(response.json, {'front': None, 'maybe': 'Maybeboard', 'both': None, 'uncategorised': None})

        with self.replies(Response({}, 500)):
            archidekt._cache.clear()
            self.assertEqual(self.client.get('/archidekt/cards?name=Elves').status_code, 502)
        self.assertEqual(self.client.get('/archidekt/cards?name=Gornog, the Red Reaper').status_code, 400)

    def test_deck_list_links_to_archidekt(self):
        page = self.client.get('/decks').text
        self.assertEqual(page.count('https://archidekt.com/decks/'), 1)
        self.assertIn('https://archidekt.com/decks/1"', page)

    def test_new_deck_from_archidekt(self):
        deck = {'name': 'Partners', 'categories': [], 'cards': [
            card('A', ['Red'], 'Commander'), card('B', ['Blue'], 'Commander'), card('C', ['Green'], 'Ramp')]}
        with self.replies(Response(deck)):
            found = archidekt.get_deck(5, {})
            page = self.client.get('/decks/edit?archidekt=5').text  # cached
        self.assertEqual((found['colours'], found['commander']), (['r', 'u'], 'A & B'))
        self.assertIn('value="A &amp; B"', page)
        self.assertEqual(page.count('checked'), 3)  # two colours and the form view

        with self.replies(Response({}, 404)):
            page = self.client.get('/decks/edit?archidekt=6')
        self.assertEqual(page.status_code, 200)
        self.assertIn('It may be private', page.text)

    def test_get_cards(self):
        def full(name, *categories, **details):
            result = card(name, [], *categories)
            result['card']['oracleCard'] |= {
                'superTypes': ['Legendary'], 'types': ['Creature'], 'subTypes': ['Elf'], 'text': 'Draw.', 'faces': []} | details
            return result

        deck = {'categories': [{'name': 'Maybeboard', 'includedInDeck': False}], 'cards': [
            full('A', 'Commander'), full('B', text='', faces=[{'text': 'Front.'}, {'text': 'Back.'}]), full('C', 'Maybeboard')]}
        with self.replies(Response(deck)):
            self.assertEqual(archidekt.get_cards(5, {}), [
                {'name': 'A', 'type': 'Legendary Creature Elf', 'text': 'Draw.', 'commander': True},
                {'name': 'B', 'type': 'Legendary Creature Elf', 'text': 'Front. // Back.', 'commander': False}])

    def test_new_decks_are_named_after_the_commander(self):
        def deck(*cards):
            return Response({'name': 'Warriors!', 'categories': [], 'cards': list(cards)})

        for cards, name in [
            ([card('Eris, Roar of the Storm // Back', ['Blue'], 'Commander')], 'Eris, Roar of the Storm'),
            ([card('Gornog, the Red Reaper', ['Red'], 'Commander')], 'Warriors!'),  # there's one already
            ([], 'Warriors!'),
        ]:
            archidekt._cache.clear()
            with self.subTest(name), self.replies(deck(*cards)):
                self.assertIn(f'name="name" value="{name}"', self.client.get('/decks/edit?archidekt=7').text)
                found = self.client.get('/archidekt/deck?id=https://archidekt.com/decks/7/x').json  # cached
                self.assertEqual(found['name'], name)
        self.assertEqual(self.client.get('/archidekt/deck?id=x').status_code, 400)


if __name__ == '__main__':
    unittest.main()
