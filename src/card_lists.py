"""Records of every card type and card name, from Scryfall's official lists."""
from src import mtg_set_checker as checker
from src.matching import best_matches
from src.record import Record

TYPE_CATALOGS = {
    'supertypes': 'supertype',
    'card-types': 'card type',
    'creature-types': 'creature',
    'planeswalker-types': 'planeswalker',
    'land-types': 'land',
    'artifact-types': 'artifact',
    'enchantment-types': 'enchantment',
    'spell-types': 'spell',
    'battle-types': 'battle',
}


def search_types(text: str, headers: dict) -> list[dict]:
    """Types to suggest for one that's partly typed, with what kind of type each is."""
    kinds = _types.load(headers)
    return [{'name': name, 'kind': ', '.join(kinds[name])} for name in best_matches(text, kinds)]


def is_type(text: str, headers: dict) -> bool:
    return text.lower() in _types.load(headers)


def search_names(text: str, headers: dict) -> list[dict]:
    """Card names to suggest for one that's partly typed."""
    return [{'name': name} for name in best_matches(text, _names.load(headers))]


def _catalog(name: str, headers: dict) -> list[str]:
    return checker._request(f'{checker.API}/catalog/{name}', headers)['data']


def _download_types(headers: dict) -> dict[str, list[str]]:
    types = {}
    for catalog, kind in TYPE_CATALOGS.items():
        for name in _catalog(catalog, headers):
            types.setdefault(name.lower(), []).append(kind)
    return types


def _download_names(headers: dict) -> list[str]:
    # There's no way to search for a name with quotes in it
    return [name for name in _catalog('card-names', headers) if '"' not in name]


_types = Record('scryfall_types.json', _download_types)
_names = Record('scryfall_names.json', _download_names)
