import os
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
    query = '(' + build_query(deck) + ')'

    if 'commander' in deck:
        query = f'commander:{deck["commander"]} {query}'

    if 'exclude' in deck:
        query = f'{query} -{build_query(deck["exclude"])}'

    if 'prepend' in deck:
        query = deck['prepend'] + ' ' + query

    if 'append' in deck:
        query = query + ' ' + deck['append']

    return query


def build_query(node):
    if isinstance(node, dict):
        parts = []

        for key, value in node.items():

            if key == "all":
                parts.append(
                    "(" + " ".join(build_query(x) for x in value) + ")"
                )

            elif key == "any":
                if isinstance(value, list):
                    parts.append(
                        "(" + " or ".join(build_query(x) for x in value) + ")"
                    )
                else:
                    # object containing fields
                    terms = []

                    for field, vals in value.items():

                        if not isinstance(vals, list):
                            vals = [vals]

                        terms.append(
                            "(" + " or ".join(f"{field}{operator(v)}{encapsulate_string(v)}" for v in vals) + ")"
                        )

                    parts.append("(" + " ".join(terms) + ")")

            elif key in ('commander', 'exclude', 'prepend', 'append'):
                continue

            else:

                if isinstance(value, list):
                    parts.append(" or ".join(f'{key}{operator(v)}{encapsulate_string(v)}' for v in value))
                else:
                    parts.append(f"{key}{operator(value)}{encapsulate_string(value)}")

        query = " or ".join(parts)
        return query

    raise TypeError(node)


def operator(string):
    for op in ['>=', '<=', '>', '<', '=']:
        if op in str(string):
            return ''
    return ':'


def encapsulate_string(string):
    return f'\"{string}"' if ' ' in str(string) else string


def load_decks() -> dict[str, dict]:
    with open(DECKS_FILE) as f:
        return yaml.safe_load(f) or {}


def get_deck_cards(deck: dict, setlist: list[str], headers: dict) -> list[dict]:
    """Return the new cards in the given sets that match a single deck's query."""
    sets = 'set:' + ' or set:'.join(setlist)
    query = f'({get_query(deck)}) ({sets}) not:reprint not:token (legal:commander or date>today)'

    cached = _cache_get(query)
    if cached is not None:
        return cached

    cards = []
    url = f"{API}/cards/search"
    params = {"order": "rarity", "q": query}
    while url:
        data = _request(url, headers, params)
        if data is None:
            break
        cards.extend(_parse_card(card) for card in data['data'])
        # next_page already contains the full query string
        url, params = data.get('next_page'), None

    _cache_set(query, cards)
    return cards


def get_sets(headers: dict) -> list[dict]:
    cached = _cache_get('sets')
    if cached is not None:
        return cached

    data = _request(f"{API}/sets", headers) or {'data': []}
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
    }


def _request(url: str, headers: dict, params: dict | None = None) -> dict | None:
    """GET from Scryfall within its rate limit. Returns None if nothing matched."""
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
        if response.status_code == 404:
            return None
        data = response.json()
    except requests.RequestException as e:
        raise ScryfallError("Couldn't reach Scryfall.") from e

    if data.get('object') == 'error':
        raise ScryfallError(data.get('details', 'Scryfall returned an error.'))
    return data


def _cache_get(key: str):
    expires, value = _cache.get(key, (0, None))
    return value if time.monotonic() < expires else None


def _cache_set(key: str, value) -> None:
    _cache[key] = (time.monotonic() + CACHE_SECONDS, value)


def main():
    get_sets({"User-Agent": "MTGSetChecker/1.0", "Accept": "application/json"})

if __name__ == "__main__":
    main()
