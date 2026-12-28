import os
import tempfile
import unittest
from unittest.mock import patch

from frontend.app import app
from src import archidekt, suggestions
from src import mtg_set_checker as checker


def profile(size=10, types=None, **tags):
    return {'size': size, 'tags': {tag.replace('_', '-'): n for tag, n in tags.items()}, 'types': types or {}}


class SuggestionsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profiles = {
            1: profile(types={'elf': 6, 'human': 3}, removal=5, typal_elf=4, mill=2, alliteration=9),
            2: profile(types={'human': 3}, removal=5),
            3: profile(types={'human': 3}, removal=5),
        }
        for patcher in [
            patch.object(suggestions, 'CACHE_FILE', os.path.join(folder.name, 'cache.json')),
            patch.object(archidekt, 'get_profile', side_effect=self.get_profile),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)

    def get_profile(self, deck_id, headers):
        found = self.profiles[deck_id]
        if isinstance(found, Exception):
            raise found
        return found

    def test_suggests_what_sets_the_deck_apart(self):
        self.assertEqual(suggestions.suggest(1, [1, 2, 3], {}), {
            'type': [{'value': 'elf', 'count': 6}],
            'otag': [{'value': 'typal-elf', 'count': 4}],
        })

    def test_other_decks_are_remembered(self):
        suggestions.suggest(1, [2, 3], {})
        archidekt.get_profile.reset_mock()
        suggestions.suggest(1, [2, 3], {})
        self.assertEqual([call.args[0] for call in archidekt.get_profile.call_args_list], [1])

    def test_closest_tag(self):
        self.assertIsNone(suggestions.closest_tag('typcal-elf'))  # nothing to go on yet
        suggestions.suggest(1, [], {})
        self.assertEqual(suggestions.closest_tag('typcal-elf'), 'typal-elf')
        self.assertIsNone(suggestions.closest_tag('vehicle'))

        client = app.test_client()
        with patch.object(checker, 'tag_exists', side_effect=lambda tag, headers: tag == 'typal-elf'):
            self.assertEqual(client.get('/tags?name=typcal-elf').json, {'exists': False, 'closest': 'typal-elf'})
            self.assertEqual(client.get('/tags?name=typal-elf').json, {'exists': True})
        with patch.object(checker, 'tag_exists', return_value=False):
            self.assertIsNone(client.get('/tags?name=typcal-elf').json['closest'])

    def test_unreadable_decks_are_skipped(self):
        self.profiles[2] = archidekt.DeckNotFound('private')
        self.assertEqual(suggestions.suggest(1, [2, 3], {})['otag'][0]['value'], 'typal-elf')

        self.profiles[1] = archidekt.DeckNotFound('private')
        response = app.test_client().get('/archidekt/suggestions?id=1')
        self.assertEqual((response.status_code, response.json), (502, {'error': 'private'}))
        self.assertEqual(app.test_client().get('/archidekt/suggestions?id=x').status_code, 400)


class ProfileTest(unittest.TestCase):
    def test_profile(self):
        def card(category, types, subtypes, tags, inherited):
            return {'categories': [category], 'card': {'oracleCard': {
                'name': '', 'types': types, 'subTypes': subtypes, 'oTags': tags, 'inheritedTags': inherited}}}

        deck = {'categories': [{'name': 'Maybeboard', 'includedInDeck': False}], 'cards': [
            card('Ramp', ['Creature'], ['Elf'], ["man-o'-war", 'gains +1/+1 counters'], ['mill']),
            card('Ramp', ['Land'], ['Forest'], ['mill'], ['mill']),
            card('Maybeboard', ['Creature'], ['Elf'], ['mill'], []),
        ]}
        with patch.object(archidekt, '_get', return_value=deck):
            self.assertEqual(archidekt.get_profile(1, {}), {
                'size': 2,
                'tags': {'man-o-war': 1, 'gains-pp-counters': 1, 'mill': 2},
                'types': {'elf': 1},
            })


if __name__ == '__main__':
    unittest.main()
