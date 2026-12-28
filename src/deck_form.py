"""Convert decks to and from the values shown in the deck editor.

A deck can be edited as a form, a plain Scryfall search or YAML. The form can't
show everything YAML can, so 'simple' says whether it can show a given deck.
"""
import re

import yaml

from src import deck_store, search_fields
from src import mtg_set_checker as checker

COLOURS = [('w', 'White'), ('u', 'Blue'), ('b', 'Black'), ('r', 'Red'), ('g', 'Green'), ('c', 'Colourless')]

FIELDS = [
    ('type', 'Card types', 'warrior'),
    ('oracle', 'Rules text', 'whenever you gain life'),
    ('keyword', 'Keywords', 'flying'),
    ('otag', 'Scryfall tags', 'typal-warrior'),
    ('art', 'Art tags', 'dragon'),
    ('name', 'Card names', 'massacre'),
    ('mv', 'Mana value', '>=6'),
]

# Parts of a search that narrow down the cards for a deck, rather than describe what it wants
CONSTRAINTS = {
    'commander', 'id', 'identity', 'ci', 'c', 'color', 'colour', 'f', 'format', 'legal', 'banned', 'restricted',
    'is', 'not', 's', 'set', 'e', 'edition', 'in', 'game', 'year', 'date', 'lang', 'language',
    'order', 'direction', 'unique', 'prefer', 'include', 'display',
}

MAX_THEME = 1000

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
        'archidekt': '',
        'theme': '',
    }


def values_from_deck(deck) -> dict:
    values = blank_values()
    info, deck = _split_info(deck)
    values['archidekt'] = str(info.get('archidekt', ''))
    values['theme'] = info.get('theme', '')
    values['search'] = checker.get_query(deck)
    values['yaml'] = deck_store.dump(deck)
    if isinstance(deck, str):
        values['mode'] = 'search'
        fields = search_fields.from_search(deck)
        values['yaml'] = deck_store.dump(fields or deck)
        deck = fields if fields and _is_simple(fields) else None
    elif not _is_simple(deck):
        values['mode'] = 'yaml'
        deck = None
    values['simple'] = deck is not None

    if values['simple']:
        values['colours'] = list(_colour_letters(deck.get('commander', '')))
        values['match'] = _to_lines(deck)
        values['exclude'] = _to_lines(deck.get('exclude', {}))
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
    values['archidekt'] = form.get('archidekt', '').strip()
    values['theme'] = tidy_theme(form.get('theme', ''))
    return values


def deck_from_values(values: dict):
    """The deck described by the values, or None if it has no rules."""
    info, rules = _split_info(_rules_from_values(values))
    if values['archidekt']:
        info['archidekt'] = parse_archidekt(values['archidekt'])
    if values['theme']:
        info['theme'] = values['theme']
    return _join_info(info, rules)


def tidy_theme(text: str) -> str:
    return ' '.join(text.split())[:MAX_THEME].strip()


def add_rule(values: dict, field: str, value: str, exclude: bool = False) -> str:
    """The values' YAML with another alternative for cards to match, or another kind of card to exclude."""
    rules = _rules_from_values(values | {'mode': 'yaml'}) or {}
    if not isinstance(rules, dict) or 'search' in rules:
        raise deck_store.DeckError("Suggestions can't be added to a plain search.")

    if exclude:
        excluded = rules.get('exclude') or {}
        if not isinstance(excluded, dict):
            raise deck_store.DeckError("The deck's exclude rules need to be fields for this to be added.")
        return deck_store.dump(rules | {'exclude': excluded | {field: _with_value(excluded, field, value)}})

    rule = _with_value(rules, field, value)
    if field in rules:
        return deck_store.dump(rules | {field: rule})

    # Keep it with the other simple rules, above any nested ones
    nested = ('all', 'any', 'exclude', 'prepend', 'append')
    before = {k: v for k, v in rules.items() if k not in nested}
    after = {k: v for k, v in rules.items() if k in nested}
    return deck_store.dump({**before, field: rule, **after})


def _with_value(node: dict, field: str, value: str):
    """A field's value with another one added."""
    value = int(value) if value.isdecimal() else value
    existing = _as_list(node.get(field) or [])
    if value not in existing:
        existing = [*existing, value]
    return existing if len(existing) > 1 else existing[0]


def keep_fields(deck, previous):
    """The deck, as separate fields if it's a search that can be and the previous version was too."""
    info, rules = _split_info(deck)
    if not isinstance(rules, str) or not isinstance(_split_info(previous)[1], dict):
        return deck
    fields = search_fields.from_search(rules)
    if not fields:
        return deck
    return _join_info(info, fields)


def form_problem(deck) -> dict | None:
    """Why the form can't show a deck, or None if it can. Includes a corrected search if there's a likely one."""
    _, rules = _split_info(deck)
    try:
        deck_store.check(rules)
    except deck_store.DeckError as e:
        return {'text': str(e), 'fixed': None, 'keeps_yaml': False}
    keeps_yaml = not isinstance(rules, str) or search_fields.from_search(rules) is not None
    if (deck_from_search(rules) is not None) if isinstance(rules, str) else _is_simple(rules):
        return None
    fixed = _bracketed(rules) if isinstance(rules, str) else None
    if fixed and deck_from_search(fixed):
        return {
            'text': 'It has an "or" outside brackets, so its colours and exclusions don\'t apply to everything.',
            'fixed': fixed,
            'keeps_yaml': keeps_yaml,
        }
    return {'text': 'It has rules that are too detailed for the form.', 'fixed': None, 'keeps_yaml': keeps_yaml}


def _bracketed(text: str) -> str | None:
    """A search with an 'or' outside brackets, changed so that its constraints apply to every alternative."""
    try:
        terms = deck_store.search_terms(text)
    except deck_store.DeckError:
        return None
    if not any(term.lower() == 'or' for term in terms):
        return None
    rest = [term for term in terms if term.lower() not in ('or', 'and')]
    constraints = list(dict.fromkeys(term for term in rest if _is_constraint(term)))
    wanted = [term for term in rest if not _is_constraint(term)]
    # Each side needs exactly one thing to look for, or adding brackets would change more than the constraints
    if len(wanted) != sum(term.lower() == 'or' for term in terms) + 1:
        return None
    before = [term for term in constraints if not term.startswith('-')]
    after = [term for term in constraints if term.startswith('-')]
    return ' '.join([*before, f'({" or ".join(wanted)})', *after])


def deck_from_search(text: str) -> dict | None:
    """The fields that mean the same as a search, or None if the form couldn't show it.

    That takes colours, one list of alternatives and any exclusions, like
    'commander:green (type:elf or otag:mill) -type:wall'.
    """
    deck = search_fields.from_search(text)
    return deck if deck and _is_simple(deck) else None


def add_to_search(text: str, field: str, value: str) -> str:
    """A Scryfall search with another alternative for cards to match.

    It's added next to what the search already looks for, so that colours and
    exclusions apply to it too: 'id:g t:elf' becomes 'id:g (t:elf or otag:mill)'.
    """
    rule = _search_rule(field, value)
    terms = deck_store.search_terms(text)
    if any(term.lower() == 'or' for term in terms):
        # Each side of an 'or' has its own constraints, so keep the ones they share
        sides = [[]]
        for term in terms:
            if term.lower() == 'or':
                sides.append([])
            else:
                sides[-1].append(term)
        shared = [term for term in sides[0] if _is_constraint(term) and all(term in side for side in sides)]
        return ' '.join([*terms, 'or', *shared, rule])

    terms = [term for term in terms if term.lower() != 'and']
    wanted = [term for term in terms if not _is_constraint(term)]
    if not wanted:
        return ' '.join([*terms, rule])

    if len(wanted) == 1 and wanted[0].startswith('('):
        inside = wanted[0][1:-1].strip()
        inner = deck_store.search_terms(inside)
        if rule in inner:
            return text
        is_list = len(inner) == 1 or any(term.lower() == 'or' for term in inner)
        group = f'({inside} or {rule})' if is_list else f'(({inside}) or {rule})'
    elif wanted == [rule]:
        return text
    else:
        group = f'({wanted[0]} or {rule})' if len(wanted) == 1 else f'(({" ".join(wanted)}) or {rule})'
    at = terms.index(wanted[0])
    rest = [term for term in terms[at:] if _is_constraint(term)]
    return ' '.join([*terms[:at], group, *rest])


def exclude_from_search(text: str, field: str, value: str) -> str:
    """A Scryfall search that also leaves out cards that match a rule."""
    rule = f'-{_search_rule(field, value)}'
    terms = deck_store.search_terms(text)
    if rule in terms:
        return text
    if any(term.lower() == 'or' for term in terms):
        # Otherwise it would only apply to the last alternative
        return f'({" ".join(terms)}) {rule}'
    return ' '.join([*terms, rule])


def _search_rule(field: str, value: str) -> str:
    return f'{field}{checker.operator(value)}{checker.encapsulate_string(value)}'


def _is_constraint(term: str) -> bool:
    key = re.match(r'[a-z]+(?=[:=<>!])', term.lower())
    return term.startswith('-') or bool(key and key[0] in CONSTRAINTS)


def _split_info(deck) -> tuple:
    """Separate what a deck is about, like its Archidekt ID, from its rules."""
    if not isinstance(deck, dict):
        return {}, deck
    info = {key: deck[key] for key in checker.INFO_FIELDS if deck.get(key)}
    rules = {key: value for key, value in deck.items() if key not in checker.INFO_FIELDS}
    if set(rules) == {'search'}:
        rules = rules['search']
    return info, rules


def _join_info(info: dict, rules):
    if not rules or not info:
        return rules or None
    if isinstance(rules, str):
        rules = {'search': rules}
    elif not isinstance(rules, dict):
        return rules
    return {key: info[key] for key in checker.INFO_FIELDS if key in info} | rules


def parse_archidekt(text: str) -> int:
    match = re.fullmatch(r'(\d+)', text) or re.search(r'archidekt\.com/decks/(\d+)', text)
    if not match:
        raise deck_store.DeckError('Use the link to the Archidekt deck, or the number in it.')
    return int(match[1])


def colours(deck) -> list[str]:
    """The names of a deck's colours, or nothing if it doesn't clearly say."""
    if not isinstance(deck, (dict, str)):
        return []
    query = checker.get_query(deck)
    try:
        terms = deck_store.search_terms(query)
    except deck_store.DeckError:
        terms = query.split()
    names = '|'.join(['commander', *(alias for alias, field in search_fields.ALIASES.items() if field == 'commander')])
    found = {match[1] for term in terms if (match := re.fullmatch(rf'(?:{names})(?::|<?=)(.+)', term, re.IGNORECASE))}
    letters = _colour_letters(found.pop()) if len(found) == 1 else None
    return [name for letter, name in COLOURS if letter in (letters or '')]


def rule_in_colours(deck, field: str, value: str) -> dict:
    """A deck with a single rule and the same colours as another deck."""
    letters = ''.join(letter for letter, name in COLOURS if name in colours(deck))
    return ({'commander': letters} if letters else {}) | {field: value}


def _rules_from_values(values: dict):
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
        # The form drops any quotes, as it doesn't need them for spaces
        key in names and all(isinstance(v, (str, int, float)) and '"' not in str(v) for v in _as_list(value))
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
