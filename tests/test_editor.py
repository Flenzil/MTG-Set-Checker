import os
import re
import tempfile
import unittest
from unittest.mock import patch

from frontend.app import app
from src import mtg_set_checker as checker


class EditorTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, 'decks.yaml')
        with open(path, 'w') as f:
            f.write('Elves:\n  type: elf\n')
        patcher = patch.object(checker, 'DECKS_FILE', path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = app.test_client()

    def version(self):
        page = self.client.get('/decks/edit?name=Elves').text
        return page.split('name="version" value="')[1].split('"')[0]

    def test_add_edit_delete(self):
        new = self.client.post('/decks/edit', data={'name': 'Cats & <Dogs>', 'mode': 'search', 'search': 't:cat'})
        self.assertEqual(new.status_code, 302)
        self.assertIn('Cats &amp; &lt;Dogs&gt;', self.client.get('/decks').text)

        self.client.post('/decks/edit', data={
            'name': 'Elves', 'original': 'Elves', 'version': self.version(), 'mode': 'form', 'match-type': 'elf\r\ndruid'})
        self.assertEqual(checker.load_decks()['Elves'], {'type': ['elf', 'druid']})

        self.client.post('/decks/delete', data={'original': 'Elves', 'version': self.version()})
        self.assertEqual(list(checker.load_decks()), ['Cats & <Dogs>'])

    def test_no_deck_file_yet(self):
        os.unlink(checker.DECKS_FILE)
        self.assertEqual(self.client.get('/decks').status_code, 200)
        with patch.object(checker, 'get_sets', return_value=[]):
            self.assertIn('Add your first deck', self.client.get('/').text)
        self.client.post('/decks/edit', data={'name': 'Cats', 'mode': 'search', 'search': 't:cat'})
        self.assertEqual(checker.load_decks(), {'Cats': 't:cat'})

    def test_rejected_save_keeps_what_was_typed(self):
        response = self.client.post('/decks/edit', data={'name': 'Elves', 'mode': 'form', 'match-type': 'druid'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('already a deck called Elves', response.text)
        self.assertIn('druid</textarea>', response.text)

    def test_opens_in_the_chosen_view(self):
        def view(url):
            page = self.client.get(url).text
            chosen = re.search(r'name="mode" value="(\w+)"[^>]* checked>', page)[1]
            return chosen, page.split('data-saved-as="')[1].split('"')[0]

        self.assertEqual(view('/decks/edit?name=Elves'), ('form', 'form'))
        self.assertEqual(view('/decks/edit?name=Elves&view=yaml'), ('yaml', 'form'))
        self.assertEqual(view('/decks/edit'), ('form', ''))

    def test_syntax_errors_are_not_saved(self):
        for data in [{'mode': 'search', 'search': 't:cat (o:draw'}, {'mode': 'yaml', 'yaml': 'append: o:"draw'}]:
            response = self.client.post('/decks/edit', data={'name': 'Cats', **data})
            self.assertEqual(response.status_code, 400)
            self.assertIn('never closed', response.text)
        self.assertEqual(list(checker.load_decks()), ['Elves'])

    def test_save_and_switch(self):
        response = self.client.post('/decks/edit', data={
            'name': 'Big elves', 'original': 'Elves', 'version': self.version(), 'mode': 'form', 'match-type': 'elf',
            'view': 'yaml'})
        self.assertEqual(response.location, '/decks/edit?name=Big+elves&view=yaml')
        self.assertEqual(checker.load_decks(), {'Big elves': {'type': 'elf'}})

    def test_preview(self):
        found = {'total': 1, 'warnings': ['Bad term'], 'cards': [{'name': 'A', 'set': 'x', 'link': '', 'img': ['']}]}
        with patch.object(checker, 'preview_deck', return_value=found) as preview:
            response = self.client.post('/decks/preview', data={'mode': 'search', 'search': 't:elf'})
            self.assertEqual(preview.call_args.args[0], 't:elf')
        self.assertEqual((response.json['total'], response.json['warnings']), (1, ['Bad term']))
        self.assertNotIn('Select', response.json['html'])

    def test_preview_errors(self):
        self.assertEqual(self.client.post('/decks/preview', data={'mode': 'form'}).status_code, 400)
        with patch.object(checker, 'preview_deck', side_effect=checker.RateLimited(5)):
            response = self.client.post('/decks/preview', data={'mode': 'search', 'search': 't:elf'})
        self.assertEqual((response.status_code, response.json['retry_after']), (429, 6))

    def test_all_matches(self):
        page = self.client.get('/decks/matches?name=Elves&order=released').text
        self.assertRegex(page, r'aria-current="true">Newest')
        self.assertEqual(self.client.get('/decks/matches?name=Gone').location, '/decks')

        found = {'total': 9, 'more': True, 'warnings': [], 'cards': [
            {'name': 'A', 'set': 'x', 'link': '', 'img': [''], 'types': ['Creature — Elf'], 'texts': []}]}
        with patch.object(checker, 'get_matches', return_value=found) as matches:
            results = self.client.get('/decks/matches/cards?name=Elves&order=edhrec&page=2').json
        self.assertEqual(matches.call_args.args[1:3], ('edhrec', 2))
        self.assertEqual((results['total'], results['more']), (9, True))
        self.assertIn('value="1x A (x)"', results['html'])
        for query in ['name=Gone&order=edhrec', 'name=Elves&order=rude', 'name=Elves&order=edhrec&page=0']:
            self.assertEqual(self.client.get(f'/decks/matches/cards?{query}').status_code, 400)

    def test_theme(self):
        response = self.client.post('/decks/theme', data={'name': 'Elves', 'theme': ' Tree\n<huggers> '})
        self.assertEqual(response.json, {'theme': 'Tree <huggers>'})
        for url in ['/decks', '/decks/matches?name=Elves', '/decks/edit?name=Elves']:
            self.assertIn('Tree &lt;huggers&gt;', self.client.get(url).text)
        self.assertEqual(self.client.post('/decks/theme', data={'name': 'Gone', 'theme': 'x'}).status_code, 400)

        self.client.post('/decks/edit', data={
            'name': 'Elves', 'original': 'Elves', 'version': self.version(), 'mode': 'search', 'search': 't:elf', 'theme': 'New'})
        self.assertEqual(checker.load_decks()['Elves'], {'theme': 'New', 'type': 'elf'})

    def test_other_sites_cannot_submit(self):
        response = self.client.post('/decks/delete', headers={'Origin': 'https://example.com'})
        self.assertEqual(response.status_code, 403)


if __name__ == '__main__':
    unittest.main()
