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


if __name__ == '__main__':
    unittest.main()
