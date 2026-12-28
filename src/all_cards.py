"""A record of what every card says, from Scryfall's official bulk data.

It's for counting how many cards match a rule without searching for them.
"""
import datetime

from src import mtg_set_checker as checker
from src.record import Record, bulk_data


def load(headers: dict) -> list[dict]:
    """Every playable card, with the same details as search results have."""
    return _record.load(headers)


def _download(headers: dict) -> list[dict]:
    today = datetime.date.today().isoformat()
    cards = {}
    # It has each artwork of a card
    for data in bulk_data('unique_artwork', headers):
        # The same as checker.PLAYABLE
        if 'token' in data['layout'] or (data['legalities']['commander'] != 'legal' and data['released_at'] <= today):
            continue
        card = {'name': data['name'], **checker._rules_details(data)}
        known = cards.setdefault(tuple(card['oracle_ids']), card)
        known['illustration_ids'] = list(dict.fromkeys(known['illustration_ids'] + card['illustration_ids']))
    return list(cards.values())


_record = Record('scryfall_cards.json', _download)
