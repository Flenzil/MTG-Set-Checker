"""A record of every keyword that Scryfall can search for, from its official lists.

They cover keyword abilities like flying, keyword actions like scry and ability
words like landfall.
"""
import difflib
import json
import os
import re

from src import mtg_set_checker as checker
from src.record import BASE_DIR, Record

# Scryfall has none
DESCRIPTIONS_FILE = os.path.join(BASE_DIR, 'keyword_descriptions.json')

CATALOGS = ['keyword-abilities', 'keyword-actions', 'ability-words']

# In the lists, but no card can be found by them
UNSEARCHABLE = {
    'abandon', 'absorb', 'activate', 'attach', 'cast', 'counter', 'create', 'destroy', 'discard', 'exchange', 'exile',
    'friends forever', 'harness', 'planeswalk', 'play', 'poisonous', 'reveal', 'sacrifice', 'set in motion', 'shuffle',
    'tap', 'untap', 'vote',
}


def simplify(keyword: str) -> str:
    """Scryfall ignores spaces and punctuation, so 'jump start' is the same as 'Jump-start'."""
    return re.sub(r'[^a-z0-9]', '', keyword.lower())


def _dashed(keyword: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', keyword.lower()).strip('-')


def load(headers: dict) -> list[str]:
    return _record.load(headers)


def exists(keyword: str, headers: dict) -> bool:
    """Whether Scryfall knows a keyword. Ones that aren't on record are looked up, in case they're new."""
    return simplify(keyword) in map(simplify, load(headers)) or checker.keyword_exists(keyword, headers)


def search(text: str, headers: dict) -> list[dict]:
    """Keywords to suggest for one that's partly typed, best matches first."""
    # So 'land-' doesn't match 'landfall'
    ended_words = f'-{_dashed(text)}-' if text.endswith(('-', ' ')) else ''
    text = simplify(text)
    if not text:
        return []

    def rank(keyword):
        if ended_words not in f'-{_dashed(keyword)}':
            return None
        name = simplify(keyword)
        if name == text:
            return 0
        if name.startswith(text):
            return 1
        words = keyword.split()
        if any(simplify(''.join(words[i:])).startswith(text) for i in range(1, len(words))):
            return 2
        return 3 if text in name and len(text) > 2 else None

    ranks = {keyword: rank(keyword) for keyword in load(headers)}
    matches = sorted((rank, keyword) for keyword, rank in ranks.items() if rank is not None)
    descriptions = _read_descriptions()
    return [{'name': keyword, 'description': descriptions.get(keyword, '')} for _, keyword in matches]


def closest(keyword: str, headers: dict) -> str | None:
    """The most similar keyword, for fixing typos."""
    matches = difflib.get_close_matches(keyword.lower(), load(headers), n=1, cutoff=0.8)
    return matches[0] if matches else None


def _read_descriptions() -> dict[str, str]:
    with open(DESCRIPTIONS_FILE, encoding='utf-8') as f:
        return json.load(f)


def _download(headers: dict) -> list[str]:
    names = {
        name.lower()
        for catalog in CATALOGS
        for name in checker._request(f'{checker.API}/catalog/{catalog}', headers)['data']
    }
    return sorted(names - UNSEARCHABLE)


_record = Record('scryfall_keywords.json', _download)
