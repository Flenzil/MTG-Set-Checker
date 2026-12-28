import gzip
import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from frontend.app import app
from src import mtg_set_checker as checker
from src import spelling, tags


def record(id, label, cards=(), children=(), aliases=()):
    return {
        'id': id, 'label': label, 'slug': label.replace('+1/+1', 'p1-p1').replace(' ', '-'), 'description': None,
        'child_ids': list(children), 'aliases': list(aliases), 'taggings': [{'oracle_id': card} for card in cards],
    }


RECORDS = [
    record(1, 'mill', children=[2, 3]),
    record(2, 'mill-self', cards='ab'),
    record(3, 'mill-opponent', cards='bc') | {'description': 'From Scryfall.'},
    record(4, 'gains +1/+1 counters', cards='a', aliases=['gets bigger']),
    record(5, 'unused'),
]


class TagsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with open(os.path.join(folder.name, 'ours.json'), 'w') as f:
            json.dump({'mill': 'Ours.', 'mill-opponent': 'Not needed.'}, f)
        body = '\n'.join(json.dumps(r) for r in RECORDS).encode()
        for patcher in [
            patch.object(tags.oracle.record, 'path', os.path.join(folder.name, 'tags.json')),
            patch.object(tags.oracle, 'descriptions_file', os.path.join(folder.name, 'ours.json')),
            patch.object(tags.oracle.record, 'data', None),
            patch.object(tags.oracle.record, 'check_after', 0.0),
            patch.object(checker, '_request', return_value={'data': [{'type': 'oracle_tags', 'jsonl_download_uri': 'x'}]}),
            patch.object(checker, 'tag_exists', return_value=False),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(tags.requests, 'get', return_value=Mock(content=gzip.compress(body)))
        self.get = patcher.start()
        self.addCleanup(patcher.stop)

    def forget(self):
        tags.oracle.record.data = None

    def test_record(self):
        self.assertEqual({name: tag['cards'] for name, tag in tags.oracle.load({}).items()}, {
            'mill': 3, 'mill-self': 2, 'mill-opponent': 2, 'gains-pp-counters': 1})
        for name in ['mill', 'Mill', 'gains-pp-counters', 'gains-p1-p1-counters', 'gets-bigger', 'mill self']:
            self.assertTrue(tags.oracle.exists(name, {}), name)
        self.assertFalse(tags.oracle.exists('unused', {}))
        self.assertEqual(tags.oracle.closest('mill slef', {}), 'mill-self')
        self.assertEqual(tags.oracle.closest('gains +1/+1 counters', {}), 'gains-pp-counters')

    def test_tags_of_a_card(self):
        with (
            patch.object(tags.oracle.cards_record, 'path', tags.oracle.record.path + '.cards'),
            patch.object(tags.oracle.cards_record, 'data', None),
            patch.object(tags.oracle.cards_record, 'check_after', 0.0),
        ):
            self.assertEqual(tags.oracle.tags_of('a', {}), {'mill', 'mill-self', 'gains-pp-counters'})
            self.assertEqual(tags.oracle.tags_of('c', {}), {'mill', 'mill-opponent'})
            self.assertEqual(tags.oracle.tags_of('d', {}), set())
        self.assertEqual(tags.oracle.find('gets bigger', {})[0], 'gains-pp-counters')

    def test_downloaded_once_a_week(self):
        tags.oracle.load({})
        tags.oracle.load({})
        self.forget()
        tags.oracle.load({})
        self.assertEqual(self.get.call_count, 1)

        os.utime(tags.oracle.record.path, (0, 0))
        self.forget()
        tags.oracle.load({})
        self.assertEqual(self.get.call_count, 2)

    def test_download_failure(self):
        self.get.side_effect = requests.ConnectionError()
        self.assertEqual(tags.oracle.load({}), {})
        self.assertIsNone(tags.oracle.closest('mil', {}))
        self.assertEqual(self.get.call_count, 1)  # doesn't keep retrying

        self.get.side_effect = None
        self.forget()
        tags.oracle.load({})
        os.utime(tags.oracle.record.path, (0, 0))
        self.get.side_effect = requests.ConnectionError()
        self.forget()
        self.assertIn('mill', tags.oracle.load({}))

    def test_checking_a_tag(self):
        client = app.test_client()
        self.assertEqual(client.get('/tags?name=mill-self').json, {'exists': True, 'description': '', 'cards': 2})
        self.assertEqual(client.get('/tags?name=mill-slef').json, {'exists': False})
        checker.tag_exists.return_value = True  # added since the last download
        self.assertEqual(client.get('/tags?name=vehicle').json, {'exists': True})

    def test_missing_descriptions_are_filled_in(self):
        self.assertEqual(tags.oracle.describe('mill', {})['description'], 'Ours.')
        self.assertEqual(tags.oracle.describe('mill-opponent', {})['description'], 'From Scryfall.')
        self.assertEqual(tags.oracle.describe('mill-self', {})['description'], '')

    def test_search(self):
        def names(text):
            return [tag['name'] for tag in app.test_client().get('/tags/search', query_string={'q': text}).json]

        self.assertEqual(names('mill'), ['mill', 'mill-opponent', 'mill-self'])
        self.assertEqual(names('Mill S'), ['mill-self'])
        self.assertEqual(names('self'), ['mill-self'])
        self.assertEqual(names('mill-'), ['mill-opponent', 'mill-self'])
        self.assertEqual(names('mil-'), [])
        self.assertEqual(names('+1/+1 '), ['gains-pp-counters'])
        self.assertEqual(names('+1/+1'), ['gains-pp-counters'])
        self.assertEqual(names('gets big'), ['gains-pp-counters'])  # by its other name
        self.assertEqual(names('pponent'), ['mill-opponent'])
        self.assertEqual(names('unused'), [])
        self.assertEqual(names(' '), [])
        self.assertEqual(tags.oracle.search('mill', {})[:1], [{'name': 'mill', 'description': 'Ours.', 'cards': 3}])

    def test_describe(self):
        tags.oracle.load({})['mill']['description'] = 'See *also* [self mill](https://example.com/a).'
        self.assertEqual(tags.oracle.describe('Mill', {}), {'description': 'See also self mill.', 'cards': 3})
        self.assertEqual(tags.oracle.describe('gets-bigger', {})['cards'], 1)
        self.assertEqual(tags.oracle.describe('vehicle', {}), {})

    def test_misspelled_tags_are_flagged(self):
        deck = {'otag': ['mill', 'mill-slef', 'vehicle']}
        found = [
            {'field': 'otag', 'text': 'mill-slef', 'suggestion': 'mill-self',
             'message': 'No cards have the tag "mill-slef". Did you mean "mill-self"?'},
            {'field': 'otag', 'text': 'vehicle', 'suggestion': None, 'message': 'No cards have the tag "vehicle". Check its spelling.'},
        ]
        client = app.test_client()
        with (
            patch.object(checker, 'load_decks', return_value={'Deck': deck}),
            patch.object(checker, 'get_deck_cards', return_value={'cards': [], 'warnings': ['Other']}),
        ):
            page = client.get('/decks').text
            self.assertIn('Did you mean &#34;mill-self&#34;?', page)
            self.assertEqual(page.count('Fix spelling'), 1)
            results = client.get('/deck?name=Deck&set=x').json
            self.assertEqual((results['warnings'], results['misspelled']), (['Other'], found))
            for data, expected in [
                ({'mode': 'search', 'search': 'otag:mill-slef'}, found[:1]),
                ({'mode': 'form', 'match-otag': 'mill\r\nmill-slef', 'archidekt': 'unfinished'}, found[:1]),
                ({'mode': 'form'}, []),
                ({'mode': 'yaml', 'yaml': 'otag: mill-slef: x'}, []),
            ]:
                self.assertEqual(client.post('/decks/check-spelling', data=data).json, expected)

            checker.tag_exists.side_effect = checker.RateLimited(5)
            self.assertEqual(client.get('/decks').status_code, 200)

    def test_fix_tag(self):
        path = os.path.join(os.path.dirname(tags.oracle.record.path), 'decks.yaml')
        before = 'mill-slef deck:\n  # mine\n  otag:   [mill, mill-slef]\n\nOther: otag:mill-slef otag:mill-slef-x\n'
        with open(path, 'w') as f:
            f.write(before)
        client = app.test_client()
        with patch.object(checker, 'DECKS_FILE', path):
            for name, tag in [('Gone', 'mill-slef'), ('Other', 'mlil-slef'), ('Other', 'vehicle')]:
                self.assertEqual(client.post('/decks/fix-spelling', data={'name': name, 'field': 'otag', 'text': tag}).status_code, 400)
            for name in ['mill-slef deck', 'Other']:
                self.assertEqual(client.post('/decks/fix-spelling', data={'name': name, 'field': 'otag', 'text': 'mill-slef'}).status_code, 200)
        with open(path) as f:
            self.assertEqual(f.read(), 'mill-slef deck:\n  # mine\n  otag:   [mill, mill-self]\n\nOther: otag:mill-self otag:mill-slef-x\n')

    def test_no_warnings_without_a_record(self):
        self.get.side_effect = requests.ConnectionError()
        self.assertEqual(spelling.misspelled({'otag': 'mill-slef'}, {}), [])
        checker.tag_exists.assert_not_called()

    def test_art_tags(self):
        records = [
            record(1, "dragon's lair", aliases=['grotte de dragón']) | {'taggings': [{'illustration_id': 'a'}, {'illustration_id': 'b'}]},
            record(2, 'mill') | {'taggings': [{'illustration_id': 'a'}]},
        ]
        self.get.return_value = Mock(content=gzip.compress('\n'.join(map(json.dumps, records)).encode()))
        checker._request.return_value = {'data': [
            {'type': 'oracle_tags', 'jsonl_download_uri': 'x'}, {'type': 'art_tags', 'jsonl_download_uri': 'art'}]}
        with (
            patch.object(tags.art.record, 'path', os.path.join(os.path.dirname(tags.oracle.record.path), 'art.json')),
            patch.object(tags.art.record, 'data', None),
            patch.object(tags.art.record, 'check_after', 0.0),
        ):
            client = app.test_client()
            self.assertEqual(client.get('/art-tags/search?q=drag').json, [{'name': 'dragons-lair', 'description': '', 'artworks': 2}])
            self.assertEqual(self.get.call_args.args[0], 'art')
            self.assertEqual(client.get('/art-tags/search?q=dragón').json[0]['name'], 'dragons-lair')
            self.assertEqual(tags.art.describe('mill', {}), {'description': '', 'artworks': 1})  # not the card tag's
            for text in ['art:dragons-liar', 'atag:dragons-liar t:elf']:
                self.assertEqual(spelling.misspelled(text, {}), [{
                    'field': 'art', 'text': 'dragons-liar', 'suggestion': 'dragons-lair',
                    'message': 'No art has the tag "dragons-liar". Did you mean "dragons-lair"?'}])
            checker.tag_exists.assert_called_with('art', 'dragons-liar', {})


if __name__ == '__main__':
    unittest.main()
