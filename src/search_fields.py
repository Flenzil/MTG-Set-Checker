"""Turn a Scryfall search into the fields that a deck is written with in YAML."""
import re

from src import deck_store
from src import mtg_set_checker as checker

# Other names that Scryfall has for some fields
ALIASES = {
    't': 'type', 'o': 'oracle', 'kw': 'keyword', 'oracletag': 'otag', 'function': 'otag', 'atag': 'art', 'arttag': 'art',
    'cmc': 'mv', 'manavalue': 'mv',
    'id': 'commander', 'identity': 'commander', 'ci': 'commander',
}


def from_search(text: str) -> dict | None:
    """The fields that mean the same as a search, or None if there's no way to write them."""
    try:
        meaning = _parse(text)
        deck = _build(meaning)
        # Only trust it if it leads back to the same search
        if _comparable(_parse(checker.get_query(deck))) == _comparable(meaning):
            return deck
    except (ValueError, deck_store.DeckError):
        pass
    return None


# A search is parsed into ('and', [...]), ('or', [...]), ('not', x) and ('term', field, value),
# where the value includes any operator other than a colon.

def _parse(text: str) -> tuple:
    sides = [[]]
    for word in deck_store.search_terms(text):
        if word.lower() == 'or':
            sides.append([])
        elif word.lower() != 'and':
            sides[-1].append(_parse_term(word))
    if not all(sides):
        raise ValueError(text)
    return _group('or', [_group('and', side) for side in sides])


def _parse_term(text: str) -> tuple:
    if text.startswith('-'):
        return ('not', _parse_term(text[1:]))
    if text.startswith('('):
        if not text.endswith(')'):
            raise ValueError(text)
        return _parse(text[1:-1])

    match = re.fullmatch(r'([a-z]+)(:|[<>!]?=|[<>])(.+)', text, re.IGNORECASE)
    if not match:
        raise ValueError(text)
    field, operator, value = match[1].lower(), match[2], match[3]
    if value[0] == value[-1] and value[0] in '"\'' and len(value) > 2 and value[1] != '/':
        # They come back if there's a space. Without one, they stay if they might be needed
        if ' ' in value or re.fullmatch(r'[\w-]+', value[1:-1]):
            value = value[1:-1]
    return ('term', ALIASES.get(field, field), value if operator == ':' else operator + value)


def _group(kind: str, parts: list[tuple]) -> tuple:
    flat = []
    for part in parts:
        flat.extend(part[1] if part[0] == kind else [part])
    return flat[0] if len(flat) == 1 else (kind, flat)


def _comparable(node: tuple, negated: bool = False) -> tuple:
    """The same for any two searches that only differ in their order, brackets or how they exclude things."""
    if node[0] == 'not':
        return _comparable(node[1], not negated)
    if node[0] == 'term':
        return ('term', negated, *node[1:])
    kind = {'and': 'or', 'or': 'and'}[node[0]] if negated else node[0]
    parts = set()
    for part in node[1]:
        part = _comparable(part, negated)
        parts |= part[1] if part[0] == kind else {part}
    return next(iter(parts)) if len(parts) == 1 else (kind, frozenset(parts))


def _build(node: tuple) -> dict:
    """A whole deck. Its colours and exclusions apply to everything, so they're kept separate."""
    parts = node[1] if node[0] == 'and' else [node]
    colours = [part for part in parts if part[0] == 'term' and part[1] == 'commander'][:1]
    unwanted = [part[1] for part in parts if part[0] == 'not']
    wanted = [part for part in parts if part not in colours and part[0] != 'not']

    deck = {'commander': colours[0][2]} if colours else {}
    if wanted:
        deck |= _alternatives(_group('and', wanted))
    if unwanted:
        deck['exclude'] = _alternatives(_group('or', unwanted))
    return deck


def _alternatives(node: tuple) -> dict:
    """Fields where a card needs to match any one."""
    fields, groups = {}, []
    for part in node[1] if node[0] == 'or' else [node]:
        negated = part[0] == 'not'
        if negated and part[1][0] != 'term':
            # Not either of them means neither the one nor the other
            kind = {'and': 'or', 'or': 'and'}[part[1][0]]
            part = _group(kind, [each[1] if each[0] == 'not' else ('not', each) for each in part[1][1]])
            groups.append(part)
        elif part[0] == 'and':
            groups.append(part)
        else:
            _, field, value = part[1] if negated else part
            field = 'id' if field == 'commander' else field
            value = int(value) if value.isdecimal() else value
            values = fields.setdefault(f'-{field}' if negated else field, [])
            if value not in values:
                values.append(value)

    built = {field: values if len(values) > 1 else values[0] for field, values in fields.items()}
    nodes = [
        {'all': [_alternatives(part) for part in group[1]]} if group[0] == 'and' else _alternatives(group)
        for group in groups
    ]
    if len(nodes) == 1 and not set(nodes[0]) & set(built):
        built |= nodes[0]
    elif nodes:
        built['any'] = nodes
    return built
