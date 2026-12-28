import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from frontend.app import app
from src import archidekt, assistant, card_lists, config, keywords, tags
from src import mtg_set_checker as checker

CARDS = [
    {'name': 'Kenessos', 'type': 'Legendary Creature Merfolk', 'text': 'If you would scry,\nscry more.', 'commander': True},
    {'name': 'Kraken', 'type': 'Creature Kraken', 'text': 'Big.', 'commander': False},
    {'name': 'Island', 'type': 'Basic Land Island', 'text': '', 'commander': False},
]


def rule(field, value, part='match'):
    return {'part': part, 'field': field, 'value': value, 'reason': 'Because.'}


class AssistantTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        tag = {'cards': 50, 'description': 'Scries.', 'aliases': []}
        for patcher in [
            patch.object(config, 'CONFIG_FILE', os.path.join(folder.name, 'config.yaml')),
            patch.object(checker, 'DECKS_FILE', os.path.join(folder.name, 'decks.yaml')),
            patch.object(assistant.shutil, 'which', return_value='/bin/claude'),
            patch.object(archidekt, 'get_cards', return_value=CARDS),
            patch.object(checker, 'tag_exists', return_value=False),
            patch.object(checker, 'keyword_exists', return_value=False),
            patch.object(tags.oracle.record, 'data', {'repeatable-scry': tag, 'rare': tag | {'cards': 2}}),
            patch.object(tags.art.record, 'data', {'sea-serpent': tag | {'cards': 9}}),
            patch.object(keywords._record, 'data', ['Landfall']),
            patch.object(card_lists._types, 'data', {'kraken': ['creature']}),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = app.test_client()

    def ask(self, reply, **form):
        if isinstance(reply, list):
            reply = {'is_error': False, 'structured_output': {'summary': 'Krakens.', 'rules': reply}}
        self.client.post('/settings/ai', data={'on': 'true'})
        result = reply if isinstance(reply, Exception) else None
        completed = subprocess.CompletedProcess([], 0, reply if isinstance(reply, str) else json.dumps(reply, default=str), '')
        with patch.object(assistant.subprocess, 'run', side_effect=result, return_value=completed) as self.run_claude:
            return self.client.post('/decks/ask', data={'mode': 'form', **form})

    def test_toggle(self):
        self.assertEqual(self.client.post('/decks/ask').status_code, 403)
        self.assertRegex(self.client.get('/decks/edit').text, r'id="ai-panel" hidden')
        self.client.post('/settings/ai', data={'on': 'true'})
        self.assertNotRegex(self.client.get('/decks/edit').text, r'id="ai-panel" hidden')
        self.client.post('/settings/ai', data={'on': 'false'})
        self.assertFalse(assistant.is_enabled())

        with patch.object(assistant.shutil, 'which', return_value=None):
            self.client.post('/settings/ai', data={'on': 'true'})
            self.assertNotIn('AI suggestions', self.client.get('/decks/edit').text)
            self.assertEqual(self.client.post('/decks/ask').status_code, 403)

    def test_works_without_a_theme(self):
        response = self.ask([rule('type', 'Kraken')], archidekt='7', **{'match-type': 'octopus'})
        self.assertEqual(response.json['summary'], 'Krakens.')
        prompt = self.run_claude.call_args.kwargs['input']
        self.assertIn('<commander>\nKenessos | Legendary Creature Merfolk | If you would scry, scry more.\n</commander>', prompt)
        self.assertIn('<cards>\nKraken | Creature Kraken | Big.\nIsland | Basic Land Island |\n</cards>', prompt)
        self.assertIn('<current_rules>\ntype: octopus\n</current_rules>', prompt)
        self.assertIn('<tags>\nrepeatable-scry\n</tags>', prompt)
        self.assertNotIn('<theme>', prompt)

        self.ask([], archidekt='7', theme='Sea monsters', mode='yaml', yaml='type: octopus')
        self.assertIn('<current_rules>\ntype: octopus\n</current_rules>\n\n<theme>\nSea monsters\n</theme>', self.run_claude.call_args.kwargs['input'])

    def test_has_no_tools(self):
        self.ask([], archidekt='7')
        command = self.run_claude.call_args.args[0]
        self.assertEqual(command[command.index('--tools') + 1], '')
        self.assertIn('--strict-mcp-config', command)

    def test_works_without_a_decklist(self):
        with patch.object(checker, 'get_card', return_value={'name': 'Six', 'type': 'Treefolk', 'text': 'Mill.'}):
            self.ask([], name='Six')
        self.assertIn('Six | Treefolk | Mill.', self.run_claude.call_args.kwargs['input'])
        with patch.object(checker, 'get_card', return_value=None):
            self.assertEqual(self.ask([], name='My deck', theme='Mill').status_code, 200)
            response = self.ask([], name='My deck')
        self.assertIn('give it a theme', response.json['error'])
        self.run_claude.assert_not_called()

    def test_rules_are_checked(self):
        found = {'total': 3}
        with patch.object(checker, 'get_matches', side_effect=lambda deck, *_: found if deck['oracle'] == 'scry' else {'total': 0}):
            response = self.ask([
                rule('otag', 'Repeatable Scry'), rule('otag', 'repeatable-scri'), rule('otag', 'nonsense'),
                rule('art', 'Sea Serpents'), rule('art', 'menace'),
                rule('keyword', 'landfall'), rule('keyword', 'blorp'),
                rule('type', 'Kraken', 'exclude'), rule('type', 'legendary kraken'),
                rule('mv', '>=6'), rule('mv', 'big'),
                rule('oracle', '"scry"'), rule('oracle', 'never printed'),
            ], archidekt='7')
        self.assertEqual([(r['part'], r['field'], r['value']) for r in response.json['rules']], [
            ('match', 'otag', 'repeatable-scry'), ('match', 'art', 'sea-serpent'), ('match', 'keyword', 'landfall'), ('exclude', 'type', 'kraken'),
            ('match', 'mv', '>=6'), ('match', 'oracle', 'scry')])
        self.assertEqual(response.json['rules'][0]['cards'], 50)
        self.assertEqual(response.json['rules'][1]['artworks'], 9)

    def test_scryfall_failing_keeps_the_rest(self):
        with patch.object(checker, '_request', side_effect=checker.RateLimited(5)), \
                patch.object(checker, 'tag_exists', side_effect=checker.RateLimited(5)):
            response = self.ask([rule('otag', 'nonsense'), rule('oracle', 'draw'), rule('type', 'kraken')], archidekt='7')
        self.assertEqual([r['value'] for r in response.json['rules']], ['draw', 'kraken'])

    def test_counts_in_the_decks_colours(self):
        with patch.object(checker, 'get_matches', return_value={'total': 12}) as matches:
            for form in [{'mode': 'form', 'colour': ['u', 'b']}, {'mode': 'search', 'search': 'id:dimir t:elf'}]:
                response = self.client.post('/decks/count-rule', data=form | {'rule-field': 'type', 'rule-value': 'kraken'})
                self.assertEqual(response.json, {'total': 12})
                self.assertEqual(matches.call_args.args[0], {'commander': 'ub', 'type': 'kraken'})
            self.client.post('/decks/count-rule', data={'rule-field': 'mv', 'rule-value': '>=6'})
            self.assertEqual(matches.call_args.args[0], {'mv': '>=6'})
        self.assertEqual(self.client.post('/decks/count-rule', data={'rule-field': 'x', 'rule-value': 'y'}).status_code, 400)

    def test_failures_are_explained(self):
        for reply, message in [
            ({'is_error': True, 'result': 'Usage limit reached'}, 'Usage limit reached'),
            ({'is_error': False, 'result': 'No.'}, 'no suggestions'),
            ('oops', "didn't reply properly"),
            (subprocess.TimeoutExpired('claude', 1), 'too long'),
            (OSError(), "couldn't be started"),
        ]:
            with self.subTest(message):
                response = self.ask(reply, archidekt='7')
                self.assertEqual(response.status_code, 502)
                self.assertIn(message, response.json['error'])


if __name__ == '__main__':
    unittest.main()
