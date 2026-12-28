import os
import tempfile
import unittest
from unittest.mock import patch

from src import deck_store
from src import mtg_set_checker as checker

DECKS = '''\
# My decks
Elves:
    type:   elf   # odd spacing


# The angry one
Goblins, the Red:
  commander: red
  oracle:
  - goblin

Walls: t:wall
'''


class DeckStoreTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, 'decks.yaml')
        self.write(DECKS)
        patcher = patch.object(checker, 'DECKS_FILE', self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, text):
        with open(self.path, 'w') as f:
            f.write(text)

    def read(self):
        with open(self.path) as f:
            return f.read()

    def version(self, name):
        return deck_store.version(checker.load_decks()[name])

    def save(self, name, deck, original):
        deck_store.save_deck(name, deck, original, self.version(original))

    def test_edit_leaves_the_rest_of_the_file_alone(self):
        self.save('Goblins, the Red', {'type': ['goblin', 'orc']}, 'Goblins, the Red')
        self.assertEqual(self.read(), DECKS.replace(
            '  commander: red\n  oracle:\n  - goblin', '  type:\n    - goblin\n    - orc'))

    def test_comment_before_the_next_deck_is_kept(self):
        self.save('Elves', 't:elf', 'Elves')
        self.assertEqual(self.read(), DECKS.replace('Elves:\n    type:   elf   # odd spacing', 'Elves: t:elf'))

    def test_rename_keeps_position(self):
        self.save('Orcs', {'type': 'orc'}, 'Goblins, the Red')
        self.assertEqual(list(checker.load_decks()), ['Elves', 'Orcs', 'Walls'])

    def test_add(self):
        deck_store.save_deck('Cats: Revenge', '-o:"a: b" #t')
        self.assertTrue(self.read().startswith(DECKS))
        self.assertEqual(checker.load_decks()['Cats: Revenge'], '-o:"a: b" #t')

    def test_add_to_empty_or_missing_file(self):
        self.write('')
        deck_store.save_deck('Cats', {'type': 'cat'})
        self.assertEqual(self.read(), 'Cats:\n  type: cat\n')
        os.unlink(self.path)
        deck_store.save_deck('Cats', {'type': 'cat'})
        self.assertEqual(self.read(), 'Cats:\n  type: cat\n')

    def test_delete(self):
        for name in ['Goblins, the Red', 'Walls', 'Elves']:
            deck_store.delete_deck(name, self.version(name))
            self.assertNotIn(name, checker.load_decks() if self.read().strip() else {})
        self.assertIn('# My decks', self.read())

    def test_layout_mistakes_are_explained(self):
        for deck, message in [
            ({'type': 'elf', 'exclude': [{'otag': 'mill'}]}, 'without a dash'),
            ({'type': 'elf', 'exclude': 'mill'}, 'without a dash'),
            ({'all': ['elf']}, 'Everything under "all" needs a field'),
            ({'Elves': {'type': 'elf'}}, '"Elves" can\'t have other fields'),
            ({'any': [{'otag': ['mill', {'type': 'elf'}]}]}, '"otag" can\'t have other fields'),
        ]:
            with self.subTest(deck), self.assertRaisesRegex(deck_store.DeckError, message):
                deck_store.check(deck)
        deck_store.check({'all': {'type': 'elf', 'any': [{'mv': 1}, {'mv': 2}]}, 'exclude': {'all': [{'otag': 'a'}, {'otag': 'b'}]}})

    def test_refuses_and_leaves_file_alone(self):
        old = self.version('Elves')
        cases = [
            ('', {'type': 'elf'}, None, None),
            ('Walls', {'type': 'elf'}, None, None),
            ('Walls', {'type': 'elf'}, 'Elves', old),
            ('New', {}, None, None),
            ('New', {'type': None}, None, None),
            ('New', {'exclude': ['elf']}, None, None),
            ('New', ['elf'], None, None),
            ('New', {'archidekt': 12}, None, None),
            ('New', {'archidekt': 'x', 'type': 'elf'}, None, None),
            ('New', {'search': 't:elf', 'type': 'elf'}, None, None),
            ('Elves', {'type': 'elf'}, 'Elves', 'stale'),
            ('Elves', {'type': 'elf'}, 'Gone', old),
        ]
        for case in cases:
            with self.subTest(case), self.assertRaises(deck_store.DeckError):
                deck_store.save_deck(*case)
        self.assertEqual(self.read(), DECKS)

    def test_theme(self):
        deck_store.set_theme('Elves', 'Tree: huggers')
        self.assertEqual(self.read(), DECKS.replace(
            '    type:   elf   # odd', "    theme: 'Tree: huggers'\n    type:   elf   # odd"))
        deck_store.set_theme('Elves', 'Pointy "ears" # really')
        self.assertEqual(checker.load_decks()['Elves'], {'theme': 'Pointy "ears" # really', 'type': 'elf'})
        self.assertIn('# odd spacing', self.read())
        deck_store.set_theme('Elves', '')
        self.assertEqual(checker.load_decks()['Elves'], {'type': 'elf'})

        deck_store.set_theme('Walls', 'Stay out')
        self.assertEqual(checker.load_decks()['Walls'], {'theme': 'Stay out', 'search': 't:wall'})
        self.assertEqual(checker.get_query(checker.load_decks()['Walls']), 't:wall')
        deck_store.set_theme('Walls', '')
        self.assertEqual(checker.load_decks()['Walls'], 't:wall')
        deck_store.set_theme('Walls', '')  # nothing to change
        with self.assertRaises(deck_store.DeckError):
            deck_store.set_theme('Gone', 'x')

    def test_theme_in_other_layouts(self):
        for text in ['A: {type: elf}\nB: t:b\n', 'A:\n  theme: |\n    old\n    theme\n  type: elf\nB: t:b\n']:
            with self.subTest(text):
                self.write(text)
                deck_store.set_theme('A', 'New')
                self.assertEqual(checker.load_decks(), {'A': {'theme': 'New', 'type': 'elf'}, 'B': 't:b'})


if __name__ == '__main__':
    unittest.main()
