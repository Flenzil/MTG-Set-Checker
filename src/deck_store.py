"""Add, change and remove decks in the deck file.

Only the lines belonging to the deck are touched, so comments and formatting
elsewhere in the file survive.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile

import yaml

from src import mtg_set_checker as checker


class DeckError(Exception):
    pass


class _Dumper(yaml.SafeDumper):
    # Indent lists under their key
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def dump(data) -> str:
    text = yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=float('inf'))
    # PyYAML marks the end of a document that is only a plain string
    return text.removesuffix('...\n').rstrip('\n')


def version(deck) -> str:
    """Identifies a deck's contents, to notice changes made since it was opened."""
    return hashlib.sha256(json.dumps(deck, default=str).encode()).hexdigest()[:16]


def check(deck) -> None:
    """Raise a DeckError if the deck can't be turned into a search."""
    if not deck:
        raise DeckError('Add at least one thing to look for.')
    _check_values(deck)
    if isinstance(deck, dict):
        if not isinstance(deck.get('archidekt', 0), int):
            raise DeckError('The Archidekt ID needs to be a number.')
        if not isinstance(deck.get('theme', ''), str):
            raise DeckError('The theme needs to be text.')
        if 'search' in deck and (not isinstance(deck['search'], str) or set(deck) - {*checker.INFO_FIELDS, 'search'}):
            raise DeckError("A deck with a search can't have other rules as well.")
        _check_layout(deck)
    try:
        query = checker.get_query(deck)
    except (TypeError, AttributeError) as e:
        raise DeckError("This deck isn't laid out in a way the checker understands.") from e
    if not query.strip():
        raise DeckError('Add at least one thing to look for.')
    search_terms(query)


def search_terms(text: str) -> list[str]:
    """Split a search at its spaces, keeping quotes, regular expressions and brackets whole.

    Raises a DeckError if the quotes or brackets don't match up.
    """
    terms, start, depth, i = [], 0, 0, 0
    whole = re.compile(r'''"[^"]*"|(?<=[:=])'[^']*'|(?<=[:=])/(?:\\.|[^/\\])+/(?=[\s)]|$)''')
    while i < len(text):
        match = whole.match(text, i)
        if match:
            i = match.end()
            continue
        if text[i] == '"':
            raise DeckError('There is a " in the search that is never closed.')
        depth += {'(': 1, ')': -1}.get(text[i], 0)
        if depth < 0:
            raise DeckError('There is a ) in the search without a ( before it.')
        if text[i].isspace() and not depth:
            terms.append(text[start:i])
            start = i + 1
        i += 1
    if depth:
        raise DeckError('There is a ( in the search that is never closed.')
    return [term for term in [*terms, text[start:]] if term]


def _check_values(node, name=None) -> None:
    if node is None:
        raise DeckError(f'"{name}" has no value.' if name else 'There is an empty item in a list.')
    if isinstance(node, dict):
        for key, value in node.items():
            _check_values(value, key)
    elif isinstance(node, list):
        for value in node:
            _check_values(value)


def _check_layout(node: dict) -> None:
    """Explain the mistakes that are easy to make when writing a deck by hand."""
    for key, value in node.items():
        if key == 'exclude' and not isinstance(value, dict):
            raise DeckError('Under "exclude", write each field without a dash in front, like "otag: mill".')
        if key in ('all', 'any', 'exclude'):
            for part in [value] if isinstance(value, dict) else value if isinstance(value, list) else [None]:
                if not isinstance(part, dict):
                    raise DeckError(f'Everything under "{key}" needs a field, like "otag: mill".')
                _check_layout(part)
        elif any(isinstance(v, (dict, list)) for v in (value if isinstance(value, list) else [value])):
            raise DeckError(f'"{key}" can\'t have other fields under it. Check the dashes and spaces there.')


def save_deck(name: str, deck, original: str | None = None, opened_version: str | None = None) -> None:
    """Add a deck, or replace the one called original."""
    if not name:
        raise DeckError('Give the deck a name.')
    check(deck)

    text, decks = _read()
    if name != original and name in decks:
        raise DeckError(f'There is already a deck called {name}.')

    entry = dump({name: deck})
    if original is None:
        text = f'{text.rstrip()}\n\n\n\n{entry}\n' if decks else f'{text}{entry}\n'
        decks[name] = deck
    else:
        _check_unchanged(decks, original, opened_version)
        start, end = _span(text, original)
        text = text[:start] + entry + text[end:]
        decks = {name if n == original else n: deck if n == original else d for n, d in decks.items()}
    _write(text, decks)


def link_decks(links: dict[str, int]) -> None:
    """Link decks to Archidekt decks, leaving their rules as they are written.

    Either all of the links are saved or none are.
    """
    text, decks = _read()
    for name, archidekt_id in links.items():
        if name not in decks:
            raise DeckError(f'{name} is no longer in the deck file.')
        text, decks[name] = _link(text, name, decks[name], archidekt_id)
    _write(text, decks)


def _link(text: str, name: str, deck, archidekt_id: int) -> tuple[str, dict]:
    if not isinstance(deck, dict) or 'archidekt' in deck or not deck:
        rules = deck if isinstance(deck, dict) else {'search': deck}
        deck = {**rules, 'archidekt': archidekt_id}
        check(deck)
        start, end = _span(text, name)
        return text[:start] + dump({name: deck}) + text[end:], deck

    root = yaml.compose(text, Loader=yaml.SafeLoader)
    rules = next(value for key, value in root.value if key.value == name)
    start = rules.value[0][0].start_mark
    line = f'archidekt: {archidekt_id}\n{" " * start.column}'
    return text[:start.index] + line + text[start.index:], {'archidekt': archidekt_id, **deck}


def set_theme(name: str, theme: str) -> None:
    """Change what a deck says it's about, or remove that if it's empty, leaving its rules as they are written."""
    text, decks = _read()
    if name not in decks:
        raise DeckError(f'{name} is no longer in the deck file.')
    old = decks[name]
    if (old.get('theme') if isinstance(old, dict) else None) == (theme or None):
        return
    rules = {k: v for k, v in old.items() if k != 'theme'} if isinstance(old, dict) else {'search': old}
    if theme:
        deck = {'theme': theme, **rules}
    else:
        deck = rules['search'] if set(rules) == {'search'} else rules

    root = yaml.compose(text, Loader=yaml.SafeLoader)
    node = next(value for key, value in root.value if key.value == str(name))
    current = None
    if isinstance(node, yaml.MappingNode):
        current = next((value for key, value in node.value if key.value == 'theme'), None)
    if theme and isinstance(node, yaml.MappingNode) and not node.flow_style and (not current or current.style not in ('|', '>')):
        if current:
            start, end, new = current.start_mark.index, current.end_mark.index, dump(theme)
        else:
            first = node.value[0][0].start_mark
            start = end = first.index
            new = f'{dump({"theme": theme})}\n{" " * first.column}'
    else:
        check(deck)
        start, end = _span(text, name)
        new = dump({name: deck})
    _write(text[:start] + new + text[end:], decks | {name: deck})


def replace_term(name: str, field: str, old: str, new: str) -> None:
    """Change one of a deck's tags or keywords, leaving the rest as it is written."""
    text, decks = _read()
    if name not in decks or old not in checker.find_terms(decks[name], field):
        raise DeckError(f'{name} no longer has "{old}".')

    def replace(node, key=None):
        if isinstance(node, dict):
            return {key: replace(value, key) for key, value in node.items()}
        if isinstance(node, list):
            return [replace(value, key) for value in node]
        return _replace_term(node, key, field, old, new) if isinstance(node, str) else node

    edits = []

    def find_edits(node, key=None):
        if isinstance(node, yaml.MappingNode):
            for key_node, value in node.value:
                find_edits(value, key_node.value)
        elif isinstance(node, yaml.SequenceNode):
            for value in node.value:
                find_edits(value, key)
        elif node.style in ('"', "'"):
            changed = _replace_term(node.value, key, field, old, new)
            if changed != node.value:
                quoted = json.dumps(changed, ensure_ascii=False) if node.style == '"' else changed.replace("'", "''")
                edits.append((node, quoted if node.style == '"' else f"'{quoted}'"))
        else:
            edits.append((node, _replace_term(
                text[node.start_mark.index:node.end_mark.index], key, field, old, new)))

    root = yaml.compose(text, Loader=yaml.SafeLoader)
    find_edits(next(value for key, value in root.value if key.value == str(name)))
    for node, changed in reversed(edits):
        text = text[:node.start_mark.index] + changed + text[node.end_mark.index:]
    _write(text, decks | {name: replace(decks[name])})


def _replace_term(text: str, key: str | None, field: str, old: str, new: str) -> str:
    """Change a term in a value from the deck file. The value is either the term itself or a search."""
    names = checker.TERM_NAMES[field]
    if key in names:
        return new if text == old else text
    quoted = f'"{new}"' if re.search(r'[^\w-]', new) else new
    term = re.compile(rf"""\b({'|'.join(names)}):(?:"{re.escape(old)}"|{re.escape(old)}(?![\w'!-]))""")
    return term.sub(lambda match: f'{match[1]}:{quoted}', text)


def delete_deck(name: str, opened_version: str) -> None:
    text, decks = _read()
    _check_unchanged(decks, name, opened_version)
    start, end = _span(text, name)
    _write(text[:start] + text[end:].lstrip(), {n: d for n, d in decks.items() if n != name})


def _check_unchanged(decks: dict, name: str, opened_version: str | None) -> None:
    if name not in decks:
        raise DeckError(f'{name} is no longer in the deck file.')
    if version(decks[name]) != opened_version:
        raise DeckError(f'{name} was changed in the deck file after you opened it. Reload the page to get the latest.')


def _span(text: str, name: str) -> tuple[int, int]:
    """Where a deck starts and ends, without the blank lines and comments after it."""
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    if root.flow_style:
        raise DeckError("The deck file is written on one line, so it can't be edited here.")

    starts = [key.start_mark.index for key, _ in root.value]
    names = [key.value for key, _ in root.value]
    i = names.index(str(name))
    start = starts[i]
    end = starts[i + 1] if i + 1 < len(starts) else len(text)

    lines = text[start:end].split('\n')
    while not lines[-1].strip() or lines[-1].startswith('#'):
        lines.pop()
    return start, start + len('\n'.join(lines))


def _read() -> tuple[str, dict]:
    try:
        with open(checker.DECKS_FILE, encoding='utf-8') as f:
            text = f.read()
    except FileNotFoundError:
        return '', {}
    try:
        return text, yaml.safe_load(text) or {}
    except yaml.YAMLError as e:
        raise DeckError(f"The deck file has a mistake in it, so it can't be edited here. {e}") from e


def _write(text: str, expected: dict) -> None:
    """Replace the deck file, but only if the new text holds exactly these decks."""
    try:
        matches = (yaml.safe_load(text) or {}) == expected
    except yaml.YAMLError:
        matches = False
    if not matches:
        raise DeckError("This change couldn't be saved safely, so the deck file was left alone.")

    path = os.path.realpath(checker.DECKS_FILE)
    handle, temporary = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.deck_queries')
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as f:
            f.write(text)
        if os.path.exists(path):
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
