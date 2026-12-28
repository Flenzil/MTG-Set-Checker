"""Read public decks from Archidekt.

Archidekt's API is unofficial and undocumented, so anything that goes wrong is
raised as an ArchidektError for the rest of the app to carry on without.
"""
from collections import Counter
import re
import threading
import time

import requests

from src import tags as tags_record

API = 'https://archidekt.com/api/decks'
REQUEST_INTERVAL = 0.5
# Short, so that changes made on Archidekt show up soon
CACHE_SECONDS = 5 * 60
MAX_PAGES = 10

COLOURS = {'White': 'w', 'Blue': 'u', 'Black': 'b', 'Red': 'r', 'Green': 'g'}

_lock = threading.Lock()
_next_request = 0.0
_cache = {}


class ArchidektError(Exception):
    pass


class DeckNotFound(ArchidektError):
    pass


def find_decks(username: str, headers: dict) -> list[dict]:
    """The ID and name of each of a user's public decks, most recent first."""
    decks = []
    for page in range(1, MAX_PAGES + 1):
        data = _get(f'{API}/v3/', headers, {'ownerUsername': username, 'pageSize': 50, 'page': page})
        try:
            if data['count'] < 0:
                raise ArchidektError(f'Archidekt has no user called {username}.')
            decks += [{'id': int(deck['id']), 'name': deck['name']} for deck in data['results']]
        except (KeyError, TypeError, ValueError) as e:
            raise ArchidektError("Archidekt's reply wasn't in the expected format.") from e
        if not data.get('next'):
            break
    return decks


def get_deck(deck_id: int, headers: dict) -> dict:
    """A deck's name, its commanders' names and the letters of their colours, and its cards.

    Each card maps to the category it's in if that is kept out of the deck, such
    as the maybeboard, or None if the card is in the deck itself.
    """
    data = _get(f'{API}/{deck_id}/', headers)
    try:
        outside = {c['name'] for c in data['categories'] if not c['includedInDeck']}
        cards = [card for card in data['cards'] if not card.get('deletedAt')]
        commanders = [
            card['card']['oracleCard'] for card in cards if 'Commander' in (card['categories'] or [])
        ]
        identity = {COLOURS[colour] for card in commanders for colour in card['colorIdentity']}
        places = {}
        for card in cards:
            place = next((c for c in card['categories'] or [] if c in outside), None)
            name = card_key(card['card']['oracleCard']['name'])
            # A card in both places counts as in the deck
            places[name] = place and places.get(name, place)
        return {
            'name': data['name'],
            'commander': ' & '.join(card['name'].split(' // ')[0] for card in commanders),
            'cards': places,
            'colours': sorted(identity) or (['c'] if commanders else []),
        }
    except (KeyError, TypeError) as e:
        raise ArchidektError("Archidekt's reply wasn't in the expected format.") from e


def get_cards(deck_id: int, headers: dict) -> list[dict]:
    """The name, type and rules text of each card in a deck, and whether it's a commander."""
    data = _get(f'{API}/{deck_id}/', headers)
    try:
        outside = {c['name'] for c in data['categories'] if not c['includedInDeck']}
        cards = []
        for card in data['cards']:
            categories = card['categories'] or []
            if card.get('deletedAt') or outside & set(categories):
                continue
            details = card['card']['oracleCard']
            text = details['text'] or ' // '.join(face.get('text') or '' for face in details.get('faces') or [])
            cards.append({
                'name': details['name'],
                'type': ' '.join(details['superTypes'] + details['types'] + details['subTypes']),
                'text': text,
                'commander': 'Commander' in categories,
            })
        return cards
    except (KeyError, TypeError) as e:
        raise ArchidektError("Archidekt's reply wasn't in the expected format.") from e


def get_profile(deck_id: int, headers: dict) -> dict:
    """How many of a deck's cards have each Scryfall tag and creature type."""
    data = _get(f'{API}/{deck_id}/', headers)
    tags, types, size = Counter(), Counter(), 0
    try:
        outside = {c['name'] for c in data['categories'] if not c['includedInDeck']}
        for card in data['cards']:
            if card.get('deletedAt') or outside & set(card['categories'] or []):
                continue
            details = card['card']['oracleCard']
            size += 1
            tags.update({tags_record.slug(tag) for tag in details['oTags'] + details['inheritedTags']})
            if 'Creature' in details['types']:
                types.update({type.lower() for type in details['subTypes']})
    except (KeyError, TypeError) as e:
        raise ArchidektError("Archidekt's reply wasn't in the expected format.") from e
    return {'size': size, 'tags': dict(tags), 'types': dict(types)}


def card_key(name: str) -> str:
    """Identifies a card by its front face, as sites differ on whether to add the back."""
    return name.split(' // ')[0].casefold()


def guess_matches(names: list[str], candidates: list[str]) -> dict[str, str]:
    """Pair up names with the candidates that look like the same deck.

    'Gornog' and 'Gornog warriors' both match 'Gornog, the Red Reaper', but each
    candidate is only used once, with exact matches taking priority.
    """
    guesses = {}
    for matches in (_same_name, _has_short_name):
        for name in names:
            unused = [c for c in candidates if c not in guesses.values()]
            match = next((c for c in unused if matches(name, c)), None)
            if match and name not in guesses:
                guesses[name] = match
    return guesses


def _same_name(name: str, candidate: str) -> bool:
    return _words(name) == _words(candidate)


def _has_short_name(name: str, candidate: str) -> bool:
    short_name = _words(candidate.split(',')[0])
    return bool(short_name) and set(short_name) <= set(_words(name))


def _words(name: str) -> list[str]:
    return re.findall(r'\w+', name.casefold())


def _get(url: str, headers: dict, params: dict | None = None) -> dict:
    global _next_request

    key = (url, tuple((params or {}).items()))
    # Requests take turns, so a repeated one finds the first one's answer
    with _lock:
        expires, data = _cache.get(key, (0, None))
        if time.monotonic() < expires:
            return data

        time.sleep(max(0, _next_request - time.monotonic()))
        try:
            response = requests.get(url, headers=headers, params=params, timeout=20)
            if response.status_code == 404:
                raise DeckNotFound("Archidekt couldn't find that deck. It may be private.")
            if response.status_code != 200:
                raise ArchidektError(f'Archidekt returned an error ({response.status_code}).')
            data = response.json()
        except requests.RequestException as e:
            raise ArchidektError("Couldn't reach Archidekt.") from e
        finally:
            _next_request = time.monotonic() + REQUEST_INTERVAL

        _cache[key] = (time.monotonic() + CACHE_SECONDS, data)
        return data
