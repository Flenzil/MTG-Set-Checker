import unittest
from unittest.mock import patch

from frontend.app import app
from src import all_cards, fit, tags
from src import mtg_set_checker as checker


def card(name, types='Creature — Bear', text='', **details):
    return {'name': name, 'set': 'x', 'link': '', 'img': [], 'types': [types], 'texts': [text], 'keywords': [], 'mv': 2,
            'colours': 'w', 'oracle_ids': [name], 'illustration_ids': [f'art {name}']} | details


class FitTest(unittest.TestCase):
    def setUp(self):
        checker._cache.clear()

        def record(cards, aliases=()):
            return {'cards': cards, 'aliases': list(aliases), 'description': ''}

        for tag_list, all_tags, by_card in [
            (tags.oracle, {'typal-horse': record(30, ['horse-tribal']), 'token-maker': record(9000)},
             {'Lord': 'token-maker typal-horse', 'Maker': 'token-maker'}),
            (tags.art, {'horse': record(400)}, {'art Painting': 'horse'}),
        ]:
            for tag_record, data in [(tag_list.record, all_tags), (tag_list.cards_record, by_card)]:
                patcher = patch.object(tag_record, 'data', data)
                patcher.start()
                self.addCleanup(patcher.stop)

        # Many token makers, fewer horses and one card about horses
        patcher = patch.object(all_cards._record, 'data', [
            card('Lord', 'Creature — Horse', oracle_ids=['Lord']),
            *[card('Horse', 'Creature — Horse', oracle_ids=[str(i)]) for i in range(5)],
            *[card('Maker', 'Artifact', 'Draw.', oracle_ids=['Maker']) for _ in range(20)],
            *[card('Green horse', 'Creature — Horse', colours='g') for _ in range(50)],
            card('Painting'),
            *[card(str(i)) for i in range(23)],
        ])
        patcher.start()
        self.addCleanup(patcher.stop)

    def fits(self, deck, *cards):
        return [(c['name'], c['fits']) for c in fit.rank(list(cards), deck, {})]

    def test_rank(self):
        deck = {'commander': 'white', 'type': 'horse', 'otag': ['horse-tribal', 'token-maker'], 'art': 'horse', 'exclude': {'type': 'wall'}}
        ranked = self.fits(deck, card('Maker'), card('Unknown'), card('Painting'), card('Pony', 'Creature — Horse'),
                           card('Lord', 'Creature — Horse'))
        self.assertEqual(ranked, [
            ('Lord', ['Tag: horse-tribal', 'Card type: horse', 'Tag: token-maker']),
            ('Painting', ['Art tag: horse']),
            ('Pony', ['Card type: horse']),
            ('Maker', ['Tag: token-maker']),
            ('Unknown', []),
        ])

    def test_ties_keep_their_order(self):
        cards = [card(name) for name in 'CAB']
        self.assertEqual([name for name, _ in self.fits({'mv': 2}, *cards)], ['C', 'A', 'B'])
        self.assertEqual([name for name, _ in self.fits('id:w unreadable', *cards)], ['C', 'A', 'B'])

    def test_counts_in_the_decks_colours(self):
        horse = ('term', 'type', 'horse')
        self.assertEqual(fit._count(horse, 'w', {}), (6, 50))
        self.assertEqual(fit._count(horse, None, {}), (56, 100))
        self.assertGreater(fit._weight(horse, 'w', {}), fit._weight(horse, 'wg', {}))
        self.assertEqual([fit._colours(deck) for deck in ({'commander': 'selesnya'}, 'id:c t:elf', 't:elf')], ['wg', '', None])

        # Everything counts the same without the record
        checker._cache.clear()
        with patch.object(all_cards._record, 'data', {}):
            self.assertEqual(fit._count(horse, 'w', {}), fit.TYPICAL)

    def test_download(self):
        def printing(name, artwork, legal='legal', layout='normal', released='2020-01-01'):
            return {'name': name, 'layout': layout, 'released_at': released, 'legalities': {'commander': legal},
                    'oracle_id': name, 'illustration_id': artwork, 'type_line': 'Creature', 'color_identity': ['W']}

        with patch.object(all_cards, 'bulk_data', return_value=[
            printing('A', '1'), printing('A', '2'), printing('Banned', '3', 'banned'),
            printing('New', '4', 'not_legal', released='2999-01-01'), printing('Token', '5', layout='token', released='2999-01-01'),
        ]):
            cards = all_cards._download({})
        self.assertEqual([(c['name'], c['illustration_ids'], c['colours']) for c in cards], [('A', ['1', '2'], 'w'), ('New', ['4'], 'w')])

    def test_rules_that_go_together(self):
        deck = {'commander': 'white', 'oracle': 'cards', 'all': [{'type': 'artifact'}, {'otag': 'token-maker'}]}
        self.assertEqual(self.fits(deck, card('Maker', 'Artifact'), card('Lord'), card('Relic', 'Artifact', 'Draw cards.')), [
            ('Relic', ['Rules text: “cards”']),
            ('Maker', ['Card type: artifact and Tag: token-maker']),
            ('Lord', []),
        ])

    def test_matching(self):
        subject = card('Ann, the Bold // Bob', 'Legendary Creature — Elf', 'Flying (Not trample.)\nWhen Ann enters, draw.',
                       keywords=['Jump-start'], mv=3, colours='gw')
        for field, value, expected in [
            ('type', 'legendary creature', True), ('type', 'legendary elf', False), ('type', 'elf', True), ('type', 'goblin', False),
            ('oracle', 'flying', True), ('oracle', 'trample', False), ('oracle', 'when ~ enters', True),
            ('oracle', '/^when .* draw/', True), ('oracle', '/(/', None),
            ('keyword', 'jump start', True), ('name', 'bold', True), ('name', 'cold', False),
            ('mv', '3', True), ('mv', '>3', False), ('mv', '<=3', True), ('mv', 'even', None),
            ('id', '>=g', True), ('id', 'white', False), ('id', '<=bant', True), ('id', '=c', False),
            ('otag', 'missing', False), ('power', '3', None),
        ]:
            self.assertIs(fit._matches(('term', field, value), subject, {}), expected, (field, value))
        packbeast = card('Packbeast', 'Artifact Creature — Beast', 'Packbeast is also a Cleric and Warrior.')
        self.assertIs(fit._matches(('term', 'type', 'warrior'), packbeast, {}), True)
        unknown = ('term', 'power', '3')
        self.assertIsNone(fit._matches(('and', [('term', 'type', 'elf'), unknown]), subject, {}))
        self.assertIs(fit._matches(('and', [('term', 'type', 'orc'), unknown]), subject, {}), False)
        self.assertIs(fit._matches(('or', [('term', 'type', 'elf'), unknown]), subject, {}), True)

    def test_all_matches(self):
        pages = [{'cards': [card(f'{page}-{i}') for i in range(80)], 'total': 161, 'more': True, 'warnings': []} for page in (1, 2)]
        pages.append({'cards': [card('Best', 'Creature — Horse')], 'total': 161, 'more': False, 'warnings': []})
        deck = {'type': 'horse', 'mv': 2}
        with patch.object(checker, 'get_matches', side_effect=lambda deck, order, page, headers: pages[page - 1]):
            first, second = fit.get_matches(deck, 1, {}), fit.get_matches(deck, 2, {})
            self.assertEqual((first['cards'][0]['name'], len(first['cards']), first['more']), ('Best', 100, True))
            self.assertEqual((len(second['cards']), second['more'], second['total']), (61, False, 161))
            with (
                patch.object(fit, 'SEARCH_SECONDS', -1),
                patch.object(checker, 'load_decks', return_value={'Horses': deck}),
            ):
                response = app.test_client().get('/decks/matches/cards?name=Horses&order=fit').json
                self.assertEqual(response, {'searched': 80, 'total': 161})

    def test_set_page(self):
        found = {'cards': [card('Maker'), card('Lord')], 'warnings': []}
        with (
            patch.object(checker, 'get_deck_cards', return_value=found),
            patch.object(checker, 'load_decks', return_value={'Horses': {'otag': ['typal-horse', 'token-maker']}}),
        ):
            html = app.test_client().get('/deck?name=Horses&set=x').json['html']
        self.assertLess(html.index('data-rarity="1" data-fit="1"'), html.index('data-rarity="0" data-fit="2"'))
        self.assertIn('data-fits="[&#34;Tag: typal-horse&#34;, &#34;Tag: token-maker&#34;]"', html)


if __name__ == '__main__':
    unittest.main()
