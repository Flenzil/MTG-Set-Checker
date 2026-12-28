"""How well cards fit a deck, going by which of its rules they match.

A deck's search finds cards that match any one of its rules. The more they
match the better they fit, and it says more to match a rule that few cards
in the deck's colours do.
"""
import math
import re
import time
from fractions import Fraction

from src import all_cards, deck_form, deck_store, keywords, search_fields, tags
from src import mtg_set_checker as checker
from src.matching import _dashed

PAGE_SIZE = 100
SEARCH_SECONDS = 2

# How many cards a rule is taken to match, out of how many, if they can't be counted
TYPICAL = (500, 20_000)

LABELS = {'type': 'Card type', 'oracle': 'Rules text', 'keyword': 'Keyword', 'otag': 'Tag', 'art': 'Art tag',
          'name': 'Card name', 'mv': 'Mana value', 'commander': 'Colours'}


def get_matches(deck: dict | str, page: int, headers: dict) -> dict:
    """Like checker.get_matches, but best fit first.

    That takes every match, which can be a lot of searches. If they aren't done
    after a few seconds, this only returns how many cards were 'searched' and
    the total. The next call carries on from there, as searches are cached.
    """
    started = time.monotonic()
    cards, result, scryfall_page = [], {'more': True}, 0
    while result['more']:
        if cards and time.monotonic() - started > SEARCH_SECONDS:
            return {'searched': len(cards), 'total': result['total']}
        scryfall_page += 1
        result = checker.get_matches(deck, 'fit', scryfall_page, headers)
        cards += result['cards']

    end = page * PAGE_SIZE
    return result | {'cards': rank(cards, deck, headers)[end - PAGE_SIZE:end], 'more': end < len(cards)}


def rank(cards: list[dict], deck: dict | str, headers: dict) -> list[dict]:
    """The cards from explain, best fit first and otherwise in the same order."""
    return sorted(explain(cards, deck, headers), key=lambda card: -card['fit'])


def explain(cards: list[dict], deck: dict | str, headers: dict) -> list[dict]:
    """The cards, each with the rules it matches as 'fits', the most telling first, and how well it does overall as 'fit'."""
    rules, colours = parse_rules(deck), _colours(deck)
    explained = []
    for card in cards:
        found = dict(_matched(rules, card, colours, headers)) if rules else {}  # a rule can be in more than one place
        fits = sorted(found, key=found.get, reverse=True)
        # Rules tend to overlap, so each extra one is worth less
        score = sum(found[rule] / place for place, rule in enumerate(fits, start=1))
        explained.append(card | {'fits': fits, 'fit': score})
    return explained


def parse_rules(deck: dict | str) -> tuple | None:
    """What a deck looks for, as a tree like search_fields has, or None if it can't be read."""
    try:
        rules = search_fields._parse(checker.get_query(deck))
    except (ValueError, deck_store.DeckError):
        return None
    # Every card found has these, so they say nothing about how well it fits
    parts = [part for part in (rules[1] if rules[0] == 'and' else [rules]) if part[0] != 'not' and not _is_constraint(part)]
    return search_fields._group('and', parts) if parts else None


def _is_constraint(node: tuple) -> bool:
    return node[0] == 'term' and node[1] in deck_form.CONSTRAINTS


def _matched(node: tuple, card: dict, colours: str | None, headers: dict) -> list[tuple[str, float]]:
    """The rules that a card matches, with how much each says about it."""
    if node[0] == 'term':
        return [(_label(node), _weight(node, colours, headers))] if _matches(node, card, headers) else []
    if node[0] == 'or':
        return [rule for part in node[1] for rule in _matched(part, card, colours, headers)]
    if node[0] == 'not' or _matches(node, card, headers) is False:
        return []

    # Things that have to go together are one rule
    terms = [part for part in node[1] if part[0] == 'term' and _matches(part, card, headers)]
    together = [part for part in terms if not _is_constraint(part)] or terms
    nested = [rule for part in node[1] if part[0] in ('or', 'and') for rule in _matched(part, card, colours, headers)]
    if not together:
        return nested
    return [(' and '.join(_label(part) for part in together), _weight(('and', together), colours, headers)), *nested]


def _matches(node: tuple, card: dict, headers: dict) -> bool | None:
    """Whether a card matches part of a search, or None if there's no telling without Scryfall."""
    if node[0] == 'not':
        result = _matches(node[1], card, headers)
        return None if result is None else not result
    if node[0] in ('and', 'or'):
        results = [_matches(part, card, headers) for part in node[1]]
        decisive = node[0] == 'or'
        if decisive in results:
            return decisive
        return None if None in results else not decisive

    _, field, value = node
    value = str(value).lower()
    if field == 'type':
        # Some cards have more types in their text, like 'is also a Cleric, Rogue, Warrior, and Wizard'
        more = ' '.join(re.findall(r'is also an? ([^.]+)', ' '.join(card['texts'])))
        return any(value in f'{types} {more}'.lower() for types in card['types'])
    if field == 'oracle':
        return _has_text(value, card)
    if field == 'keyword':
        return keywords.simplify(value) in map(keywords.simplify, card['keywords'])
    if field == 'name':
        return None if value.startswith('/') else _dashed(value) in _dashed(card['name'])
    if field in ('otag', 'art'):
        tag_list, ids = (tags.oracle, card['oracle_ids']) if field == 'otag' else (tags.art, card['illustration_ids'])
        found = tag_list.find(value, headers)
        return found is not None and any(found[0] in tag_list.tags_of(id, headers) for id in ids)
    if field == 'mv' and card['mv'] is not None:
        return _compare(value, card['mv'])
    if field in ('id', 'commander'):
        return _compare_colours(value, card['colours'])
    return None


def _has_text(value: str, card: dict) -> bool | None:
    # Scryfall leaves out the reminder text, and '~' stands for the card, whichever way it's referred to
    texts = [re.sub(r'\([^)]*\)', '', text).lower() for text in card['texts']]
    if '~' in value:
        names = card['name'].lower().split(' // ')
        names += [name.split(',')[0] for name in names] + [name.split()[0] for name in names if ',' in name or ' the ' in name]
        itself = '|'.join([*map(re.escape, names), 'this (?!turn|way|ability|mana)[a-z]+'])
        texts = [re.sub(rf"\b(?:{itself})\b", '~', text) for text in texts]
    if len(value) > 2 and value.startswith('/') and value.endswith('/'):
        try:
            return any(re.search(value[1:-1], text, re.MULTILINE) for text in texts)
        except re.error:
            return None
    return any(value in text for text in texts)


def _compare(value: str, amount: float) -> bool | None:
    match = re.fullmatch(r'(!=|[<>]?=?)(\d+)', value)
    if not match:
        return None
    number = Fraction(match[2])
    return {
        '': amount == number, '=': amount == number, '!=': amount != number,
        '<': amount < number, '<=': amount <= number, '>': amount > number, '>=': amount >= number,
    }[match[1]]


def _compare_colours(value: str, colours: str) -> bool | None:
    match = re.fullmatch(r'(!=|[<>]?=?)(.+)', value)
    letters = deck_form._colour_letters(match[2])
    if letters is None:
        return None
    wanted, found = set(letters) - {'c'}, set(colours)
    return {
        '': found <= wanted, '<=': found <= wanted, '<': found < wanted, '=': found == wanted, '!=': found != wanted,
        '>=': found >= wanted, '>': found > wanted,
    }[match[1]]


def _weight(node: tuple, colours: str | None, headers: dict) -> float:
    count, total = _count(node, colours, headers)
    return max(math.log2(total / max(count, 1)), 0.1)


def _count(node: tuple, colours: str | None, headers: dict) -> tuple[int, int]:
    """How many of the cards in some colours match part of a search, and how many cards there are."""
    key = ('count', repr(node), colours)
    counted = checker._cache_get(key)
    if counted is None:
        cards = [card for card in all_cards.load(headers) if colours is None or set(card['colours']) <= set(colours)]
        counted = (sum(_matches(node, card, headers) is not False for card in cards), len(cards)) if cards else TYPICAL
        checker._cache_set(key, counted)
    return counted


def _colours(deck: dict | str) -> str | None:
    """The letters of a deck's colours, or None if it doesn't clearly say."""
    names = deck_form.colours(deck)
    return ''.join(letter for letter, name in deck_form.COLOURS if name in names and letter != 'c') if names else None


def _label(node: tuple) -> str:
    _, field, value = node
    text = f'“{value}”' if field in ('oracle', 'name') else str(value)
    return f'{LABELS.get(field, field)}: {text}'
