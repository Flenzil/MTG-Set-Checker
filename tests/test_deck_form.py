import unittest

from werkzeug.datastructures import MultiDict

from src import deck_form
from src import mtg_set_checker as checker
from src.deck_form import add_rule, blank_values, deck_from_values, values_from_deck, values_from_request
from src.deck_store import DeckError


class DeckFormTest(unittest.TestCase):
    def test_simple_deck_survives_the_form(self):
        deck = {
            'commander': 'ink-treader',
            'type': 'angel',
            'oracle': ['gift', 'gains control'],
            'keyword': ['flying', 'first strike'],
            'mv': 1,
            'exclude': {'type': ['wall', 'goblin']},
        }
        values = values_from_deck(deck)
        self.assertEqual(values['mode'], 'form')
        self.assertEqual(deck_from_values(values), deck)

    def test_complex_decks_open_as_yaml(self):
        for deck in [
            {'all': [{'type': 'elf'}, {'mv': '>6'}]},
            {'type': 'elf', 'prepend': 'id:g'},
            {'type': 'elf', 'exclude': {'all': [{'type': 'elf'}]}},
        ]:
            with self.subTest(deck):
                values = values_from_deck(deck)
                self.assertEqual((values['mode'], values['simple']), ('yaml', False))
                self.assertEqual(deck_from_values(values), deck)

    def test_plain_search(self):
        values = values_from_deck('id:r t:warrior')
        self.assertEqual(values['mode'], 'search')
        self.assertEqual(deck_from_values(values), 'id:r t:warrior')

    def test_form_input_is_tidied(self):
        values = values_from_request(MultiDict([
            ('mode', 'form'), ('colour', 'g'), ('colour', 'w'),
            ('match-oracle', '  "draw a card" \r\n\r\nscry\r\n'),
        ]))
        self.assertEqual(deck_from_values(values), {'commander': 'selesnya', 'oracle': ['draw a card', 'scry']})

    def test_archidekt_link(self):
        for deck in [
            {'archidekt': 12, 'type': 'elf'},
            {'archidekt': 12, 'search': 't:elf'},
            {'archidekt': 12, 'all': [{'type': 'elf'}]},
        ]:
            with self.subTest(deck):
                values = values_from_deck(deck)
                self.assertEqual(values['archidekt'], '12')
                self.assertNotIn('archidekt', values['yaml'] + values['search'])
                self.assertEqual(deck_from_values(values), deck)

        values = values_from_deck('t:elf')
        values['archidekt'] = 'https://archidekt.com/decks/34/my_deck'
        self.assertEqual(deck_from_values(values), {'archidekt': 34, 'search': 't:elf'})
        values['archidekt'] = 'my deck'
        with self.assertRaises(DeckError):
            deck_from_values(values)

    def test_add_rule_to_yaml(self):
        def added(text, field='otag', value='mill'):
            return add_rule(blank_values() | {'yaml': text}, field, value)

        self.assertEqual(added(''), 'otag: mill')
        self.assertEqual(added('otag: ramp'), 'otag:\n  - ramp\n  - mill')
        self.assertEqual(added('otag: [ramp, mill]'), 'otag:\n  - ramp\n  - mill')
        self.assertEqual(
            added('type: elf\nall:\n  -mana: "{g}"\nexclude:\n  type: wall'),
            "type: elf\notag: mill\nall:\n  -mana: '{g}'\nexclude:\n  type: wall",
        )
        for text in ['t:elf', 'search: t:elf', 'a: b: c']:
            with self.subTest(text), self.assertRaises(DeckError):
                added(text)

    def test_add_rule_to_search(self):
        for before, after in [
            ('', 'otag:mill'),
            ('id:g', 'id:g otag:mill'),
            ('id:g t:elf', 'id:g (t:elf or otag:mill)'),
            ('t:elf mv<=3 id:g -t:wall', '((t:elf mv<=3) or otag:mill) id:g -t:wall'),
            ('id:g (t:elf or o:"a (b") -t:wall', 'id:g (t:elf or o:"a (b" or otag:mill) -t:wall'),
            ('id:g (not:permanent (t:a or t:b))', 'id:g ((not:permanent (t:a or t:b)) or otag:mill)'),
            ('(t:a or t:b) (o:c or o:d)', '(((t:a or t:b) (o:c or o:d)) or otag:mill)'),
            ('id:g t:elf or id:g t:bear', 'id:g t:elf or id:g t:bear or id:g otag:mill'),
            ('o:/a (b|c\\)/ and id:g', '(o:/a (b|c\\)/ or otag:mill) id:g'),
            ('id:b (name:x or oracle:/- or t:a)', 'id:b (name:x or oracle:/- or t:a or otag:mill)'),
            ('id:g (t:elf or otag:mill)', 'id:g (t:elf or otag:mill)'),
        ]:
            with self.subTest(before):
                self.assertEqual(deck_form.add_to_search(before, 'otag', 'mill'), after)
        self.assertEqual(deck_form.add_to_search('t:elf', 'type', 'time lord'), '(t:elf or type:"time lord")')
        for text in ['(t:elf', 't:elf)', ')(', 'o:"a']:
            with self.subTest(text), self.assertRaises(DeckError):
                deck_form.add_to_search(text, 'otag', 'mill')

    def test_theme(self):
        for rules in [{'type': 'elf'}, 't:elf or o:"draw two"', {'all': [{'type': 'elf'}, {'mv': 3}], 'exclude': {'type': 'wall'}}]:
            for info in [{'theme': 'Evil: machines'}, {'archidekt': 5, 'theme': 'Evil: machines'}]:
                deck = info | (rules if isinstance(rules, dict) else {'search': rules})
                with self.subTest(deck):
                    values = values_from_deck(deck)
                    self.assertEqual(values['theme'], 'Evil: machines')
                    self.assertNotIn('Evil', values['search'] + values['yaml'])
                    self.assertEqual(deck_from_values(values), deck)
                    self.assertNotIn('Evil', checker.get_query(deck))
                    self.assertEqual(deck_from_values(values | {'theme': '', 'archidekt': ''}), rules)
        self.assertEqual(deck_form.keep_fields({'theme': 'A', 'search': 't:elf'}, {'theme': 'B', 'type': 'elf'}), {'theme': 'A', 'type': 'elf'})
        self.assertEqual(deck_form.tidy_theme('  Evil\r\n machines '), 'Evil machines')

    def test_add_exclusions(self):
        for before, after in [
            ('t:elf', 't:elf -type:wall'),
            ('id:g (t:elf or o:elf) -mv>6', 'id:g (t:elf or o:elf) -mv>6 -type:wall'),
            ('t:elf or o:elf', '(t:elf or o:elf) -type:wall'),
            ('t:elf -type:wall', 't:elf -type:wall'),
        ]:
            with self.subTest(before):
                self.assertEqual(deck_form.exclude_from_search(before, 'type', 'wall'), after)
        self.assertEqual(deck_form.exclude_from_search('t:elf', 'mv', '>=6'), 't:elf -mv>=6')

        def excluded(text):
            return add_rule(blank_values() | {'yaml': text}, 'type', 'wall', exclude=True)

        self.assertEqual(excluded('type: elf'), 'type: elf\nexclude:\n  type: wall')
        self.assertEqual(excluded('exclude:\n  type: elf\n'), 'exclude:\n  type:\n    - elf\n    - wall')
        with self.assertRaises(DeckError):
            excluded('exclude: elf')

    def test_searches_that_fit_the_form(self):
        for text, deck in [
            ('id:g (atag:forest or t:elf) -arttag:skull',
             {'commander': 'g', 'art': 'forest', 'type': 'elf', 'exclude': {'art': 'skull'}}),
            ('commander:green (type:elf or otag:mill) -type:wall',
             {'commander': 'green', 'type': 'elf', 'otag': 'mill', 'exclude': {'type': 'wall'}}),
            ('id:g t:elf', {'commander': 'g', 'type': 'elf'}),
            ('t:elf OR kw:"first strike" or T:druid', {'type': ['elf', 'druid'], 'keyword': 'first strike'}),
            ('(t:elf or (o:"draw a card" or mv>=6)) and id:g', {
                'commander': 'g', 'type': 'elf', 'oracle': 'draw a card', 'mv': '>=6'}),
            ('mv:1 -t:wall -(o:x or t:"elf")', {'mv': 1, 'exclude': {'type': ['wall', 'elf'], 'oracle': 'x'}}),
        ]:
            with self.subTest(text):
                self.assertEqual(deck_form.deck_from_search(text), deck)
                self.assertIsNone(deck_form.form_problem(text))
        for text in [
            '', 'elf', 'id:g t:elf or t:druid', 't:elf o:draw', 'id:g (t:elf o:draw)', '(t:elf or -t:druid)',
            '(t:elf or produces:g)', 'id:g id:u', 'commander:>=red', '-(t:elf t:druid)', '(t:elf', 'o:"{t}"', 't:elf or or t:x',
            '(id:g or t:elf)',
        ]:
            with self.subTest(text):
                self.assertIsNone(deck_form.deck_from_search(text))

    def test_or_outside_brackets(self):
        for text, fixed in [
            ('id:g (t:elf or t:x) or t:druid -t:wall', 'id:g ((t:elf or t:x) or t:druid) -t:wall'),
            ('id:g t:elf o:draw or t:druid', None),
            ('id:g (t:elf o:draw)', None),
        ]:
            self.assertEqual(deck_form.form_problem(text)['fixed'], fixed)

    def test_syntax_errors_are_explained(self):
        for text, problem in [
            ('id:w (t:elf or (t:x)', 'never closed'), ('t:elf)', 'without a ('), ('o:"a b', 'never closed'),
            ('t:elf o:x', 'too detailed'),
        ]:
            self.assertIn(problem, deck_form.form_problem(text)['text'])

    def test_keep_fields(self):
        search = {'archidekt': 1, 'search': 'id:g t:elf'}
        self.assertEqual(deck_form.keep_fields(search, {'type': 'elf'}), {'archidekt': 1, 'commander': 'g', 'type': 'elf'})
        self.assertEqual(deck_form.keep_fields('id:g elf', {'type': 'elf'}), 'id:g elf')
        self.assertEqual(
            deck_form.keep_fields('id:g t:elf o:x', {'type': 'elf'}),
            {'commander': 'g', 'all': [{'type': 'elf'}, {'oracle': 'x'}]})
        for previous in ['t:elf', None, {'archidekt': 1, 'search': 't:elf'}]:
            self.assertEqual(deck_form.keep_fields(search, previous), search)

    def test_blank_and_broken(self):
        self.assertIsNone(deck_from_values(values_from_request(MultiDict())))
        with self.assertRaisesRegex(DeckError, 'line 2'):
            deck_from_values(values_from_request(MultiDict({'mode': 'yaml', 'yaml': 'a: b\nc: d: e'})))

    def test_colours(self):
        self.assertEqual(deck_form.colours({'commander': 'selesnya', 'type': 'elf'}), ['White', 'Green'])
        self.assertEqual(deck_form.colours({'commander': 'c'}), ['Colourless'])
        self.assertEqual(deck_form.colours('commander:red t:elf'), ['Red'])
        self.assertEqual(deck_form.colours({'archidekt': 1, 'search': 'id:u t:elf'}), ['Blue'])
        for deck, names in [
            ('commander:red (t:elf o:x) produces:r', ['Red']),
            ('commander:green (t:elf) or t:druid', ['Green']),
            ('commander:white (t:horse or (t:pegasus)', ['White']),
            ({'commander': 'simic', 'all': [{'id>': 'g'}, {'type': 'elf'}]}, ['Blue', 'Green']),
            ({'all': [{'type': 'elf'}, {'mv': 1}], 'prepend': 'id<=g'}, ['Green']),
        ]:
            self.assertEqual(deck_form.colours(deck), names)
        for deck in ['id:r t:elf or id:g t:druid', '(id:g or t:elf)', {'type': 'elf'}, {'commander': '>=red'}, ['elf']]:
            self.assertEqual(deck_form.colours(deck), [])


if __name__ == '__main__':
    unittest.main()
