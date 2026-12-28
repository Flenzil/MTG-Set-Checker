import os
import re
import threading
import time

import requests
import yaml

API = "https://api.scryfall.com"
DECKS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'deck_queries.yaml')

# Scryfall allows 2 searches per second and blocks clients that ignore this.
# https://scryfall.com/docs/api/rate-limits
REQUEST_INTERVAL = 0.6
CACHE_SECONDS = 60 * 60

# Only new, playable cards are of interest
PLAYABLE = 'not:token (legal:commander or date>today)'
FILTERS = f'not:reprint {PLAYABLE}'

# Ways to order cards from all sets, and which cards to include. A reprint
# doesn't make a card new, but is otherwise better to show than an old printing
ORDERS = {'edhrec': PLAYABLE, 'released': FILTERS, 'fit': PLAYABLE}
PREVIEW_CARDS = 20

# Everything Scryfall calls the terms that we check the spelling of
TERM_NAMES = {'otag': ('otag', 'oracletag', 'function'), 'art': ('art', 'atag', 'arttag'), 'keyword': ('keyword', 'kw')}

# Parts of a deck that are about it, rather than what to search for
INFO_FIELDS = ('archidekt', 'theme')

_rate_lock = threading.Lock()
_next_request = 0.0
_blocked_until = 0.0
_cache = {}


class ScryfallError(Exception):
    pass


class RateLimited(ScryfallError):
    def __init__(self, retry_after: float):
        super().__init__("Scryfall asked us to slow down.")
        self.retry_after = int(retry_after) + 1

"""
def get_cards(setlist: list[str], headers: dict) -> dict[str,list[dict]]:
    with open('deck_queries.json') as f:
        decks = json.load(f)["decks"]


    sets = 'set:' + ' or set:'.join(setlist)
    api = "https://api.scryfall.com/cards/search"
    params = [{"order": "rarity", "q": f'({deck["query"]}) ({sets}) not:reprint (legal:commander or date>today)'} for deck in decks]

    all_cards = asyncio.run(create_tasks(api, params, headers))

    cards_dict = {}

    for deck, cards in zip(decks, all_cards):
        if cards is None:
            continue
        cards_dict[deck['name']] = cards

    return cards_dict
"""

def recursive_dict(d, query):
    for property, v in d.items():
        if property == 'all':
            operator = 'and'
        else: 
            operator = 'or'

        if property == 'exclude':
            query += '-('

        if isinstance(v, dict):
            query = recursive_dict(v, query)
        elif isinstance(v, list):
            for i in v:
                if i == v[-1]:
                    query += f'{property}:{i} '
                else:
                    query += f'{property}:{i} {operator} '
        elif property == 'commander':
            query += f'{property}:{v} and '
        else:
            query += f'{property}:{v} or '
    return query


def get_query(deck):
    # A plain Scryfall search is used as it is
    if isinstance(deck, str):
        return deck
    if 'search' in deck:
        return deck['search']

    terms = build_query(deck)
    query = f'({terms})' if terms else ''

    if 'commander' in deck:
        query = f'commander:{deck["commander"]} {query}'.strip()

    if 'exclude' in deck:
        query = f'{query} -{build_group(deck["exclude"])}'

    if 'prepend' in deck:
        query = deck['prepend'] + ' ' + query

    if 'append' in deck:
        query = query + ' ' + deck['append']

    return query


def build_query(node):
    return " or ".join(build_terms(node))


def build_group(node):
    """Like build_query, but bracketed if needed so it can sit next to other terms."""
    terms = build_terms(node)
    return terms[0] if len(terms) == 1 else "(" + " or ".join(terms) + ")"


def build_terms(node):
    if not isinstance(node, dict):
        raise TypeError(node)

    terms = []

    for key, value in node.items():

        if key == "all":
            terms.append("(" + " ".join(build_group(x) for x in as_nodes(value)) + ")")

        elif key == "any":
            terms.append("(" + " or ".join(build_query(x) for x in as_nodes(value)) + ")")

        elif key in ('commander', 'exclude', 'prepend', 'append', *INFO_FIELDS):
            continue

        else:
            values = value if isinstance(value, list) else [value]
            terms.extend(f"{key}{operator(v)}{encapsulate_string(v)}" for v in values)

    return terms


def as_nodes(value):
    """all and any accept either a list of nodes or a mapping of fields."""
    if isinstance(value, dict):
        return [{field: v} for field, v in value.items()]
    return value


def operator(string):
    for op in ['>=', '<=', '>', '<', '=']:
        if op in str(string):
            return ''
    return ':'


def encapsulate_string(string):
    return f'\"{string}"' if ' ' in str(string) else string


def load_decks() -> dict[str, dict | str]:
    try:
        with open(DECKS_FILE, encoding='utf-8') as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}


def get_deck_cards(deck: dict | str, setlist: list[str], headers: dict) -> dict:
    """Find the new cards in the given sets that match a single deck's query.

    Returns the cards, plus any warnings from Scryfall about the query.
    """
    deck_query = get_query(deck)
    if not deck_query.strip():
        # Without this, every card in the set would match
        return {'cards': [], 'warnings': ['This deck has nothing to look for yet.']}

    sets = 'set:' + ' or set:'.join(setlist)
    query = f'({deck_query}) ({sets}) {FILTERS}'

    cached = _cache_get(query)
    if cached is not None:
        return cached

    cards = []
    warnings = []
    url = f"{API}/cards/search"
    params = {"order": "rarity", "q": query}
    while url:
        data = _request(url, headers, params)
        cards.extend(_parse_card(card) for card in data['data'])
        # Every page repeats the same warnings
        warnings = data.get('warnings') or warnings
        # next_page already contains the full query string
        url, params = data.get('next_page'), None

    result = {'cards': cards, 'warnings': warnings}
    _cache_set(query, result)
    return result


def get_matches(deck: dict | str, order: str, page: int, headers: dict) -> dict:
    """One page of the cards from all sets that match a deck's query.

    Returns the cards, how many there are on all pages, whether there are more
    pages, and any warnings from Scryfall about the query.
    """
    deck_query = get_query(deck)
    if not deck_query.strip():
        return {'cards': [], 'total': 0, 'more': False, 'warnings': ['This deck has nothing to look for yet.']}

    query = f'({deck_query}) {ORDERS[order]}'
    cached = _cache_get((order, page, query))
    if cached is not None:
        return cached

    # Best fit is worked out from every page, in fit.py. Until then they're in the same order as a set's cards
    scryfall_order = 'rarity' if order == 'fit' else order
    data = _request(f"{API}/cards/search", headers, {"order": scryfall_order, "q": query, "page": page})
    result = {
        'cards': [_parse_card(card) for card in data['data']],
        'total': data.get('total_cards', 0),
        'more': data.get('has_more', False),
        'warnings': data.get('warnings') or [],
    }
    _cache_set((order, page, query), result)
    return result


def preview_deck(deck: dict | str, headers: dict) -> dict:
    """Count the cards from all sets that match a deck's query, and get the newest few."""
    result = get_matches(deck, 'released', 1, headers)
    return result | {'cards': result['cards'][:PREVIEW_CARDS]}


def get_card(name: str, headers: dict) -> dict | None:
    """The name, type and rules text of the card with exactly this name, if there is one."""
    card = _request(f"{API}/cards/named", headers, {"exact": name})
    if 'name' not in card:
        return None
    faces = card.get('card_faces') or [card]
    return {
        'name': card['name'],
        'type': card.get('type_line', ''),
        'text': ' // '.join(face.get('oracle_text', '') for face in faces),
    }


def find_terms(deck: dict | str, field: str) -> list[str]:
    """What a deck's query looks for in one of the TERM_NAMES."""
    names = '|'.join(TERM_NAMES[field])
    terms = re.findall(rf"\b(?:{names}):(?:\"([^\"]+)\"|([\w'!-]+))", get_query(deck))
    return list(dict.fromkeys(quoted or plain for quoted, plain in terms))


def tag_exists(field: str, tag: str, headers: dict) -> bool:
    """Whether any card has a tag. Scryfall gives no warning about unknown ones."""
    query = f'{field}:{encapsulate_string(tag)}'
    exists = _cache_get(query)
    if exists is None:
        exists = bool(_request(f"{API}/cards/search", headers, {"q": query})['data'])
        _cache_set(query, exists)
    return exists


def keyword_exists(keyword: str, headers: dict) -> bool:
    """Whether Scryfall knows a keyword. It ignores unknown ones, with a warning."""
    # Scryfall refuses a search with nothing it understands, so include something that it does
    query = f'keyword:"{keyword}" mv>=0'
    exists = _cache_get(query)
    if exists is None:
        warnings = _request(f"{API}/cards/search", headers, {"q": query}).get('warnings') or []
        exists = not any('Unknown keyword' in warning for warning in warnings)
        _cache_set(query, exists)
    return exists


def get_sets(headers: dict) -> list[dict]:
    cached = _cache_get('sets')
    if cached is not None:
        return cached

    data = _request(f"{API}/sets", headers)
    sets = [
        {
            'name': obj['name'],
            'code': obj['code'],
            'icon': obj['icon_svg_uri'],
            'type': obj['set_type'],
            'released': obj.get('released_at', ''),
        }
        for obj in data['data']
    ]
    _cache_set('sets', sets)
    return sets


def _parse_card(card: dict) -> dict:
    # Cards with a single image (including adventure, split, etc.) have it at the
    # top level. Double-faced cards only have images on their individual faces.
    faces = [card] if 'image_uris' in card else card.get('card_faces', [])
    return {
        'name': card['name'],
        'set': card['set'],
        'link': card['scryfall_uri'],
        'img': [face['image_uris']['normal'] for face in faces if 'image_uris' in face],
        **_rules_details(card),
    }


def _rules_details(card: dict) -> dict:
    """What's needed to tell which of a deck's rules a card matches. See fit.py"""
    faces = card.get('card_faces') or [card]

    def each(field):
        return list(dict.fromkeys(value for part in (card, *faces) if (value := part.get(field))))

    return {
        'types': each('type_line'),
        'texts': each('oracle_text'),
        'keywords': card.get('keywords', []),
        'mv': next((part['cmc'] for part in (card, *faces) if 'cmc' in part), None),
        'colours': ''.join(card.get('color_identity', [])).lower(),
        'oracle_ids': each('oracle_id'),
        'illustration_ids': each('illustration_id'),
    }


def _request(url: str, headers: dict, params: dict | None = None) -> dict:
    """GET from Scryfall within its rate limit."""
    global _next_request, _blocked_until

    with _rate_lock:
        now = time.monotonic()
        if now < _blocked_until:
            raise RateLimited(_blocked_until - now)
        time.sleep(max(0, _next_request - now))
        _next_request = time.monotonic() + REQUEST_INTERVAL

    try:
        response = requests.get(url, headers=headers, params=params, timeout=20)
        if response.status_code == 429:
            retry_after = response.headers.get('Retry-After', '')
            wait = int(retry_after) if retry_after.isdigit() else 60
            _blocked_until = time.monotonic() + wait
            raise RateLimited(wait)
        data = response.json()
    except requests.RequestException as e:
        raise ScryfallError("Couldn't reach Scryfall.") from e

    if response.status_code == 404:
        # Nothing matched, which Scryfall reports as an error
        return {'data': [], 'warnings': data.get('warnings')}
    if data.get('object') == 'error':
        raise ScryfallError(data.get('details', 'Scryfall returned an error.'))
    return data


def _cache_get(key):
    expires, value = _cache.get(key, (0, None))
    return value if time.monotonic() < expires else None


def _cache_set(key, value) -> None:
    _cache[key] = (time.monotonic() + CACHE_SECONDS, value)


def main():
    get_sets({"User-Agent": "MTGSetChecker/1.0", "Accept": "application/json"})

if __name__ == "__main__":
    main()
