import unittest

from src.mtg_set_checker import build_query, get_query


class ExcludeTest(unittest.TestCase):
    def test_every_excluded_term_is_excluded(self):
        self.assertEqual(
            get_query({'type': 'elf', 'exclude': {'type': ['wall', 'goblin']}}),
            '(type:elf) -(type:wall or type:goblin)',
        )

    def test_single_term_needs_no_brackets(self):
        self.assertEqual(
            get_query({'type': 'elf', 'exclude': {'oracle': 'battlefield'}}),
            '(type:elf) -oracle:battlefield',
        )


class AllTest(unittest.TestCase):
    def test_alternatives_are_bracketed(self):
        self.assertEqual(
            build_query({'all': [{'type': ['elf', 'wall']}, {'mv': '>6'}]}),
            '((type:elf or type:wall) mv>6)',
        )

    def test_fields_must_all_match(self):
        self.assertEqual(build_query({'all': {'type': 'elf', 'oracle': 'elf'}}), '(type:elf oracle:elf)')


class AnyTest(unittest.TestCase):
    def test_list_and_fields_mean_the_same(self):
        expected = '(type:elf or oracle:elf)'
        self.assertEqual(build_query({'any': [{'type': 'elf'}, {'oracle': 'elf'}]}), expected)
        self.assertEqual(build_query({'any': {'type': 'elf', 'oracle': 'elf'}}), expected)


class DeckTest(unittest.TestCase):
    def test_plain_search_is_unchanged(self):
        self.assertEqual(get_query('id:r (t:warrior or o:coward)'), 'id:r (t:warrior or o:coward)')

    def test_archidekt_link_is_not_searched(self):
        self.assertEqual(get_query({'archidekt': 12, 'type': 'elf'}), '(type:elf)')
        self.assertEqual(get_query({'archidekt': 12, 'search': 't:elf'}), 't:elf')

    def test_commander_only(self):
        self.assertEqual(get_query({'commander': 'red'}), 'commander:red')


if __name__ == '__main__':
    unittest.main()
