import unittest

from src import mtg_set_checker as checker
from src.deck_form import values_from_deck
from src.search_fields import from_search


class SearchFieldsTest(unittest.TestCase):
    def test_conversion(self):
        for text, deck in [
            ('t:elf', {'type': 'elf'}),
            ('id:g t:elf o:"draw a card"', {'commander': 'g', 'all': [{'type': 'elf'}, {'oracle': 'draw a card'}]}),
            ('id:g (t:elf or (t:cat mv>3)) -t:wall -(o:x o:y)', {
                'commander': 'g', 'type': 'elf', 'all': [{'type': 'cat'}, {'mv': '>3'}],
                'exclude': {'type': 'wall', 'all': [{'oracle': 'x'}, {'oracle': 'y'}]}}),
            ('(t:a t:b) or (t:c -t:d)', {
                'any': [{'all': [{'type': 'a'}, {'type': 'b'}]}, {'all': [{'type': 'c'}, {'-type': 'd'}]}]}),
            ('id:g t:elf or t:druid', {'type': 'druid', 'all': [{'id': 'g'}, {'type': 'elf'}]}),
            ('id:g (t:a -(o:x or o:y))', None),
            ('t:a or -(o:x or -o:y)', None),
            ('t:a or -(o:x o:y)', None),
            ('id:g id>=u -id:b o:"{t}" is:permanent', None),
        ]:
            with self.subTest(text):
                found = from_search(text)
                self.assertIsNotNone(found)
                if deck:
                    self.assertEqual(found, deck)

    def test_impossible_ones(self):
        for text in ['', 'elf', '!"Black Lotus"', 't:elf or', '(t:elf', 'o:/a b/', 'o:a=b', '()', '- t:elf']:
            with self.subTest(text):
                self.assertIsNone(from_search(text))

    def test_search_shown_as_yaml(self):
        values = values_from_deck({'archidekt': 1, 'search': 'id:g t:elf o:x'})
        self.assertEqual((values['mode'], values['simple']), ('search', False))
        self.assertEqual(values['yaml'], 'commander: g\nall:\n  - type: elf\n  - oracle: x')
        self.assertEqual(values_from_deck('elf')['yaml'], 'elf')


if __name__ == '__main__':
    unittest.main()
