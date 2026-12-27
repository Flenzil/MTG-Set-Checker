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

    def test_guess_match(self):
        names = ['Six', 'Gornog, the Red Reaper']
        self.assertEqual(archidekt.guess_match('gornog the red reaper', names), names[1])
        self.assertEqual(archidekt.guess_match('Gornog Warriors!', names), names[1])
        self.assertIsNone(archidekt.guess_match('Sixth sense', names))

    def test_username_is_remembered_once_it_works(self):
        with self.replies(Response({'count': -1, 'results': []})):
            self.assertEqual(self.client.post('/archidekt', data={'username': 'nope'}).status_code, 400)
        self.assertEqual(config.load(), {})

        with self.replies(Response({'count': 2, 'results': [{'id': 1, 'name': 'A'}, {'id': 2, 'name': 'Gornog'}]})):
            page = self.client.post('/archidekt', data={'username': 'me'}, follow_redirects=True).text
        self.assertEqual(config.load(), {'archidekt_user': 'me'})
        self.assertIn('Linked to <a href="/decks/edit?name=Elves">', page)
        self.assertIn('Looks like Gornog, the Red Reaper', page)


if __name__ == '__main__':
    unittest.main()
