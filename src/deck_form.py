"""Convert decks to and from the values shown in the deck editor.

A deck can be edited as a form, a plain Scryfall search or YAML. The form can't
show everything YAML can, so 'simple' says whether it can show a given deck.
"""
import re

import yaml

from src import deck_store
from src import mtg_set_checker as checker

COLOURS = [('w', 'White'), ('u', 'Blue'), ('b', 'Black'), ('r', 'Red'), ('g', 'Green'), ('c', 'Colourless')]

FIELDS = [
    ('type', 'Card types', 'warrior'),
    ('oracle', 'Rules text', 'whenever you gain life'),
    ('keyword', 'Keywords', 'flying'),
    ('otag', 'Scryfall tags', 'typal-warrior'),
    ('name', 'Card names', 'massacre'),
    ('mv', 'Mana value', '>=6'),
]

# Other names that Scryfall has for the fields in the form
FIELD_ALIASES = {
    't': 'type', 'o': 'oracle', 'kw': 'keyword', 'oracletag': 'otag', 'function': 'otag', 'cmc': 'mv', 'manavalue': 'mv',
    'id': 'commander', 'identity': 'commander', 'ci': 'commander',
}

# Parts of a search that narrow down the cards for a deck, rather than describe what it wants
CONSTRAINTS = {
    'commander', 'id', 'identity', 'ci', 'c', 'color', 'colour', 'f', 'format', 'legal', 'banned', 'restricted',
    'is', 'not', 's', 'set', 'e', 'edition', 'in', 'game', 'year', 'date', 'lang', 'language',
    'order', 'direction', 'unique', 'prefer', 'include', 'display',
}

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
    }


def values_from_deck(deck) -> dict:
    values = blank_values()
    archidekt_id, deck = _split_archidekt(deck)
    values['archidekt'] = str(archidekt_id or '')
    values['search'] = checker.get_query(deck)
    values['yaml'] = deck_store.dump(deck)
    if isinstance(deck, str):
        values['mode'] = 'search'
        deck = deck_from_search(deck)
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
    return values


def deck_from_values(values: dict):
    """The deck described by the values, or None if it has no rules."""
    archidekt_id, rules = _split_archidekt(_rules_from_values(values))
    if values['archidekt']:
        archidekt_id = parse_archidekt(values['archidekt'])
    if not rules or not archidekt_id:
        return rules or None
    if isinstance(rules, str):
        rules = {'search': rules}
    elif not isinstance(rules, dict):
        return rules
    return {'archidekt': archidekt_id, **rules}


def add_rule(values: dict, field: str, value: str) -> str:
    """The values' YAML with another alternative for cards to match."""
    rules = _rules_from_values(values | {'mode': 'yaml'}) or {}
    if not isinstance(rules, dict) or 'search' in rules:
        raise deck_store.DeckError("Suggestions can't be added to a plain search.")

    existing = _as_list(rules.get(field) or [])
    if value not in existing:
        existing = [*existing, value]
    rule = existing if len(existing) > 1 else existing[0]
    if field in rules:
        return deck_store.dump(rules | {field: rule})

    # Keep it with the other simple rules, above any nested ones
    nested = ('all', 'any', 'exclude', 'prepend', 'append')
    before = {k: v for k, v in rules.items() if k not in nested}
    after = {k: v for k, v in rules.items() if k in nested}
    return deck_store.dump({**before, field: rule, **after})


def keep_fields(deck, previous):
    """The deck, as separate fields if it's a search that can be and the previous version was too."""
    archidekt_id, rules = _split_archidekt(deck)
    if not isinstance(rules, str) or not isinstance(_split_archidekt(previous)[1], dict):
        return deck
    fields = deck_from_search(rules)
    if not fields:
        return deck
    return {'archidekt': archidekt_id, **fields} if archidekt_id else fields


def form_problem(deck) -> dict | None:
    """Why the form can't show a deck, or None if it can. Includes a corrected search if there's a likely one."""
    _, rules = _split_archidekt(deck)
    if (deck_from_search(rules) is not None) if isinstance(rules, str) else _is_simple(rules):
        return None
    fixed = _bracketed(rules) if isinstance(rules, str) else None
    if fixed and deck_from_search(fixed):
        return {
            'text': 'It has an "or" outside brackets, so its colours and exclusions don\'t apply to everything.',
            'fixed': fixed,
        }
    return {'text': 'It has rules that are too detailed for the form.', 'fixed': None}


def _bracketed(text: str) -> str | None:
    """A search with an 'or' outside brackets, changed so that its constraints apply to every alternative."""
    try:
        terms = _search_terms(text)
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
    try:
        terms = [term for term in _search_terms(text) if term.lower() != 'and']
        if any(term.lower() == 'or' for term in terms):
            # Fine if there's nothing else, as each side is then an alternative
            colours, wanted, unwanted = [], [_alternatives(f'({text})')], []
        else:
            unwanted = [rule for term in terms if term.startswith('-') for rule in _alternatives(term[1:])]
            wanted = [_alternatives(term) for term in terms if not term.startswith('-')]
            colours = [rules[0][1] for rules in wanted if len(rules) == 1 and rules[0][0] == 'commander']
            wanted = [rules for rules in wanted if [field for field, _ in rules] != ['commander']]
    except (ValueError, deck_store.DeckError):
        return None
    colour_as_alternative = any(field == 'commander' for rules in wanted for field, _ in rules)
    if len(colours) > 1 or len(wanted) > 1 or colour_as_alternative:
        return None

    def fields(rules):
        node = {}
        for field, value in dict.fromkeys(rules):
            node.setdefault(field, []).append(value)
        return {field: values if len(values) > 1 else values[0] for field, values in node.items()}

    deck = {'commander': colours[0]} if colours else {}
    deck |= fields(wanted[0]) if wanted else {}
    if unwanted:
        deck['exclude'] = fields(unwanted)
    return deck if deck and _is_simple(deck) else None


def _alternatives(term: str) -> list[tuple]:
    """The fields and values in 'type:elf' or '(type:elf or otag:mill)'. ValueError if it's anything more."""
    if term.startswith('('):
        inner = _search_terms(term[1:-1].strip())
        if len(inner) % 2 == 0 or any(word.lower() != 'or' for word in inner[1::2]):
            raise ValueError(term)
        return [rule for part in inner[::2] for rule in _alternatives(part)]

    match = re.fullmatch(r'([a-z]+)(:|[<>]=?|=)(.+)', term, re.IGNORECASE)
    if not match:
        raise ValueError(term)
    field, operator, text = match[1].lower(), match[2], match[3]
    field = FIELD_ALIASES.get(field, field)
    if operator != ':':
        if field != 'mv':
            raise ValueError(term)
        value = operator + text
    elif text.startswith('"'):
        value = text[1:-1]
        # Quotes come back if there's a space, but otherwise they need to make no difference
        if ' ' not in value and not re.fullmatch(r"[\w'-]+", value):
            raise ValueError(term)
    else:
        value = int(text) if text.isdecimal() else text
    # Make sure that it's searched for in the same way
    if field != 'commander' and checker.build_terms({field: value}) != [f'{field}{operator}{checker.encapsulate_string(text.strip(chr(34)))}']:
        raise ValueError(term)
    return [(field, value)]


def add_to_search(text: str, field: str, value: str) -> str:
    """A Scryfall search with another alternative for cards to match.

    It's added next to what the search already looks for, so that colours and
    exclusions apply to it too: 'id:g t:elf' becomes 'id:g (t:elf or otag:mill)'.
    """
    rule = f'{field}:{checker.encapsulate_string(value)}'
    terms = _search_terms(text)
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
        inner = _search_terms(inside)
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


def _search_terms(text: str) -> list[str]:
    """Split a search at its spaces, keeping quotes, regular expressions and brackets whole."""
    terms, start, depth, i = [], 0, 0, 0
    while i < len(text):
        whole = re.compile(r'"[^"]*"|(?<=[:=])/(?:\\.|[^/\\])+/(?=[\s)]|$)').match(text, i)
        if whole:
            i = whole.end()
            continue
        if text[i] == '"':
            raise deck_store.DeckError('A quote in the search is never closed.')
        depth += {'(': 1, ')': -1}.get(text[i], 0)
        if depth < 0:
            break
        if text[i].isspace() and not depth:
            terms.append(text[start:i])
            start = i + 1
        i += 1
    if depth:
        raise deck_store.DeckError("The brackets in the search don't match up.")
    return [term for term in [*terms, text[start:]] if term]


def _is_constraint(term: str) -> bool:
    key = re.match(r'[a-z]+(?=[:=<>!])', term.lower())
    return term.startswith('-') or bool(key and key[0] in CONSTRAINTS)


def _split_archidekt(deck) -> tuple:
    """Separate a deck's Archidekt ID from its rules."""
    if not isinstance(deck, dict):
        return None, deck
    rules = {key: value for key, value in deck.items() if key != 'archidekt'}
    if set(rules) == {'search'}:
        rules = rules['search']
    return deck.get('archidekt'), rules


def parse_archidekt(text: str) -> int:
    match = re.fullmatch(r'(\d+)', text) or re.search(r'archidekt\.com/decks/(\d+)', text)
    if not match:
        raise deck_store.DeckError('Use the link to the Archidekt deck, or the number in it.')
    return int(match[1])


def colours(deck) -> list[str]:
    """The names of a deck's colours, or nothing if it doesn't clearly say."""
    if isinstance(deck, dict) and 'search' in deck:
        deck = deck['search']
    if isinstance(deck, str):
        deck = deck_from_search(deck)
    letters = _colour_letters(deck.get('commander', '')) if isinstance(deck, dict) else None
    return [name for letter, name in COLOURS if letter in (letters or '')]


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
