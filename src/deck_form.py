"""Convert decks to and from the values shown in the deck editor.

A deck can be edited as a form, a plain Scryfall search or YAML. The form can't
show everything YAML can, so 'simple' says whether it can show a given deck.
"""
import yaml

from src import deck_store
from src import mtg_set_checker as checker

COLOURS = [('w', 'White'), ('u', 'Blue'), ('b', 'Black'), ('r', 'Red'), ('g', 'Green'), ('c', 'Colourless')]

FIELDS = [
    ('type', 'Card types', 'warrior'),
    ('oracle', 'Rules text', 'whenever you gain life'),
    ('otag', 'Scryfall tags', 'typal-warrior'),
    ('name', 'Card names', 'massacre'),
    ('mv', 'Mana value', '>=6'),
]

COLOUR_NAMES = {
    'white': 'w', 'blue': 'u', 'black': 'b', 'red': 'r', 'green': 'g', 'colorless': 'c',
    'azorius': 'wu', 'dimir': 'ub', 'rakdos': 'br', 'gruul': 'rg', 'selesnya': 'gw',
    'orzhov': 'wb', 'izzet': 'ur', 'golgari': 'bg', 'boros': 'rw', 'simic': 'gu',
    'bant': 'gwu', 'esper': 'wub', 'grixis': 'ubr', 'jund': 'brg', 'naya': 'rgw',
    'abzan': 'wbg', 'jeskai': 'urw', 'sultai': 'bgu', 'mardu': 'rwb', 'temur': 'gur',
    'yore-tiller': 'wubr', 'glint-eye': 'ubrg', 'dune-brood': 'brgw', 'ink-treader': 'rgwu', 'witch-maw': 'gwub',
}


def blank_values() -> dict:
    return {
        'mode': 'form',
        'colours': [],
        'match': {field: '' for field, _, _ in FIELDS},
        'exclude': {field: '' for field, _, _ in FIELDS},
        'search': '',
        'yaml': '',
        'simple': True,
    }


def values_from_deck(deck) -> dict:
    values = blank_values()
    values['search'] = checker.get_query(deck)
    values['yaml'] = deck_store.dump(deck)
    values['simple'] = _is_simple(deck)

    if values['simple']:
        values['colours'] = list(_colour_letters(deck.get('commander', '')))
        values['match'] = _to_lines(deck)
        values['exclude'] = _to_lines(deck.get('exclude', {}))
    else:
        values['mode'] = 'search' if isinstance(deck, str) else 'yaml'
    return values


def values_from_request(form) -> dict:
    values = blank_values()
    if form.get('mode') in ('form', 'search', 'yaml'):
        values['mode'] = form['mode']
    values['colours'] = form.getlist('colour')
    for part in ('match', 'exclude'):
        values[part] = {field: form.get(f'{part}-{field}', '') for field, _, _ in FIELDS}
    values['search'] = form.get('search', '')
    values['yaml'] = form.get('yaml', '')
    values['simple'] = form.get('simple') != 'false'
    return values


def deck_from_values(values: dict):
    """The deck described by the values, or None if they are blank."""
    if values['mode'] == 'search':
        return ' '.join(values['search'].split()) or None

    if values['mode'] == 'yaml':
        try:
            return yaml.safe_load(values['yaml'])
        except yaml.YAMLError as e:
            mark = getattr(e, 'problem_mark', None)
            where = f' Look near line {mark.line + 1}.' if mark else ''
            raise deck_store.DeckError(f"The YAML isn't valid.{where}") from e

    deck = {}
    if values['colours']:
        deck['commander'] = _colour_name(values['colours'])
    deck.update(_from_lines(values['match']))
    exclude = _from_lines(values['exclude'])
    if exclude:
        deck['exclude'] = exclude
    return deck or None


def _is_simple(deck) -> bool:
    if not isinstance(deck, dict):
        return False
    exclude = deck.get('exclude', {})
    match = {k: v for k, v in deck.items() if k not in ('commander', 'exclude')}
    return (
        _colour_letters(deck.get('commander', '')) is not None
        and isinstance(exclude, dict)
        and _has_simple_fields(match)
        and _has_simple_fields(exclude)
    )


def _has_simple_fields(node: dict) -> bool:
    names = [field for field, _, _ in FIELDS]
    return all(
        key in names and all(isinstance(v, (str, int, float)) for v in _as_list(value))
        for key, value in node.items()
    )


def _as_list(value) -> list:
    return value if isinstance(value, list) else [value]


def _to_lines(node: dict) -> dict:
    return {field: '\n'.join(str(v) for v in _as_list(node.get(field, []))) for field, _, _ in FIELDS}


def _from_lines(fields: dict) -> dict:
    node = {}
    for field, text in fields.items():
        # Quotes are added when the search is built
        lines = [line.strip().strip('"').strip() for line in text.splitlines()]
        items = [int(line) if line.isdecimal() else line for line in lines if line]
        if items:
            node[field] = items if len(items) > 1 else items[0]
    return node


def _colour_letters(name) -> str | None:
    name = str(name).lower()
    letters = COLOUR_NAMES.get(name, name)
    return letters if set(letters) <= set('wubrgc') else None


def _colour_name(letters: list[str]) -> str:
    for name, value in COLOUR_NAMES.items():
        if set(value) == set(letters):
            return name
    return ''.join(letter for letter, _ in COLOURS if letter in letters)
