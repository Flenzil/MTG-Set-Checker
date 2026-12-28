"""Suggest rules for a deck from the cards in it.

A tag or creature type is worth suggesting if it's much more common in this deck
than in the user's other decks, which is what separates a theme from something
every deck has, like removal.
"""
import difflib
import json
import math
import os
import re
import threading
import time

from src import archidekt

CACHE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'archidekt_cache.json')
# Other decks are only a point of comparison, so they needn't be up to date
CACHE_SECONDS = 7 * 24 * 60 * 60

MIN_CARDS = 3
MIN_LIFT = 1.5
MAX_SUGGESTIONS = 25

# Tags about how a card is printed or worded, rather than what a deck does
GENERIC = re.compile(
    r'(activated|triggered)-ability|cycle(-.*)?|card-names|alliteration|unique-.*|.*-word-name|namesake-spell'
    r'|(white|blue|black|red|green)-effect|flavors-of-vanilla|(french|virtual)-vanilla|type-errata.*|typal(-creature)?'
    r'|hate|intervening-if-clause|inverted-effects|single-target-instant-sorcery'
)

_lock = threading.Lock()


def suggest(deck_id: int, other_ids: list[int], headers: dict) -> dict[str, list[dict]]:
    """The most distinctive creature types and tags of a deck, best first."""
    deck = archidekt.get_profile(deck_id, headers)
    _remember(deck_id, deck)
    others = _load_profiles([id for id in other_ids if id != deck_id], headers)
    tags = _rank(deck, others, 'tags')
    return {
        'type': _rank(deck, others, 'types'),
        'otag': [tag for tag in tags if not GENERIC.fullmatch(tag['value'])][:MAX_SUGGESTIONS],
    }


def closest_tag(tag: str) -> str | None:
    """The most similar tag among the cards in decks seen so far, for fixing typos."""
    known = {known for profile in _read_cache().values() for known in profile['tags']}
    matches = difflib.get_close_matches(tag.lower(), known, n=1, cutoff=0.8)
    return matches[0] if matches else None


def _rank(deck: dict, others: list[dict], kind: str) -> list[dict]:
    others = [other for other in others if other['size']]
    scores = {}
    for value, count in deck[kind].items():
        usual = sum(other[kind].get(value, 0) / other['size'] for other in others) / max(len(others), 1)
        lift = count / deck['size'] / (usual + 0.01)
        if count >= MIN_CARDS and lift >= MIN_LIFT:
            scores[value] = count * math.log2(lift)
    best = sorted(scores, key=lambda value: (-scores[value], value))
    return [{'value': value, 'count': deck[kind][value]} for value in best]


def _remember(deck_id: int, profile: dict) -> None:
    with _lock:
        _write_cache(_read_cache() | {str(deck_id): profile | {'expires': time.time() + CACHE_SECONDS}})


def _load_profiles(deck_ids: list[int], headers: dict) -> list[dict]:
    """What is in each deck, skipping any that can't be read."""
    with _lock:
        cache = _read_cache()
        now = time.time()
        try:
            for deck_id in deck_ids:
                if cache.get(str(deck_id), {}).get('expires', 0) > now:
                    continue
                try:
                    profile = archidekt.get_profile(deck_id, headers)
                except archidekt.DeckNotFound:
                    continue
                cache[str(deck_id)] = profile | {'expires': now + CACHE_SECONDS}
        except archidekt.ArchidektError:
            pass  # Archidekt is having trouble, so make do with the decks so far
        _write_cache(cache)
    return [cache[str(deck_id)] for deck_id in deck_ids if str(deck_id) in cache]


def _read_cache() -> dict:
    try:
        with open(CACHE_FILE, encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _write_cache(cache: dict) -> None:
    with open(CACHE_FILE + '.new', 'w', encoding='utf-8') as f:
        json.dump(cache, f)
    os.replace(CACHE_FILE + '.new', CACHE_FILE)
