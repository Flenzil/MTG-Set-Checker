"""A record of every card tag on Scryfall, from its official bulk data.

It's downloaded when first needed and then once a week. If it can't be
downloaded, an older copy is used, or an empty record if there isn't one.
"""
import difflib
import gzip
import json
import os
import re
import threading
import time

import requests

from src import mtg_set_checker as checker

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAGS_FILE = os.path.join(BASE_DIR, 'scryfall_tags.json')
# Written for the tags that Scryfall doesn't describe
DESCRIPTIONS_FILE = os.path.join(BASE_DIR, 'tag_descriptions.json')
MAX_AGE_SECONDS = 7 * 24 * 60 * 60
RETRY_SECONDS = 10 * 60

_lock = threading.Lock()
_tags = None
_check_after = 0.0


def slug(tag: str) -> str:
    """Write a tag's name the way searches do: 'gains +1/+1 counters' is 'gains-pp-counters'."""
    tag = tag.lower().replace('+1/+1', 'pp').replace('-1/-1', 'mm').replace("'", '')
    return re.sub(r'[^a-z0-9]+', '-', tag).strip('-')


def load(headers: dict) -> dict[str, dict]:
    """Every tag that any card has, by name. Each has a description, other names and a card count."""
    global _tags, _check_after

    with _lock:
        if _tags is not None and time.time() < _check_after:
            return _tags

        saved, age = _read()
        if saved is not None and age < MAX_AGE_SECONDS:
            _tags, _check_after = saved, time.time() + MAX_AGE_SECONDS - age
            return _tags
        try:
            _tags = _download(headers)
            _write(_tags)
            _check_after = time.time() + MAX_AGE_SECONDS
        except (checker.ScryfallError, requests.RequestException, OSError, ValueError, KeyError, StopIteration):
            _tags = saved or {}
            _check_after = time.time() + RETRY_SECONDS
        return _tags


def exists(tag: str, headers: dict) -> bool:
    """Whether any card has a tag. Ones that aren't on record are looked up, in case they're new."""
    name = '-'.join(tag.lower().split())  # Scryfall allows either
    return name in _names(load(headers)) or checker.tag_exists(tag, headers)


def search(text: str, headers: dict, limit: int = 8) -> list[dict]:
    """Tags to suggest for one that's partly typed: best matches first, then the most used."""
    text = slug(text)
    if not text:
        return []

    def rank(name):
        if name == text:
            return 0
        if name.startswith(text):
            return 1
        if f'-{text}' in name:
            return 2
        # Too short, and it's likely to be a coincidence: the 'pp' in 'opponent'
        return 3 if text in name and len(text) > 2 else None

    matches = []
    for name, tag in load(headers).items():
        ranks = [r for r in map(rank, (name, *tag['aliases'])) if r is not None]
        if ranks:
            matches.append((min(ranks), -tag['cards'], name))
    return [{'name': name, **describe(name, headers)} for _, _, name in sorted(matches)[:limit]]


def describe(tag: str, headers: dict) -> dict:
    """A tag's description, as plain text, and how many cards have it. Empty if it isn't on record."""
    name = '-'.join(tag.lower().split())
    tags = load(headers)
    record = tags.get(name) or next((tag for tag in tags.values() if name in tag['aliases']), None)
    if not record:
        return {}
    text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', record['description'])  # links
    text = re.sub(r'(\*{1,2})(\S(?:.*?\S)?)\1', r'\2', text)  # italics and bold
    return {'description': text, 'cards': record['cards']}


def closest(tag: str, headers: dict) -> str | None:
    """The most similar tag, for fixing typos."""
    matches = difflib.get_close_matches(slug(tag), _names(load(headers)), n=1, cutoff=0.8)
    return matches[0] if matches else None


def misspelled(deck: dict | str, headers: dict) -> list[dict]:
    """The tags in a deck's query that don't exist, with corrections. Scryfall ignores them silently."""
    if not load(headers):
        return []  # with no record, each tag would need its own search

    found = []
    for tag in checker.find_tags(deck):
        try:
            if exists(tag, headers):
                continue
        except checker.ScryfallError:
            continue  # can't be sure, so say nothing
        suggestion = closest(tag, headers)
        advice = f'Did you mean "{suggestion}"?' if suggestion else 'Check its spelling.'
        found.append({'tag': tag, 'suggestion': suggestion, 'message': f'No cards have the tag "{tag}". {advice}'})
    return found


def _names(tags: dict[str, dict]) -> set[str]:
    return set(tags).union(*(tag['aliases'] for tag in tags.values()))


def _download(headers: dict) -> dict[str, dict]:
    files = checker._request(f'{checker.API}/bulk-data', headers)['data']
    url = next(file['jsonl_download_uri'] for file in files if file['type'] == 'oracle_tags')
    response = requests.get(url, headers=headers, timeout=60)
    response.raise_for_status()
    lines = gzip.decompress(response.content).decode().splitlines()
    return _summarise([json.loads(line) for line in lines if line.strip()])


def _summarise(records: list[dict]) -> dict[str, dict]:
    by_id = {record['id']: record for record in records}
    cards = {}

    def cards_with(id):
        # A tag also covers the cards of the tags beneath it: 'mill' includes 'mill-self'
        if id not in cards:
            cards[id] = set()  # in case tags ever contain each other
            record = by_id.get(id, {'taggings': [], 'child_ids': []})
            found = {tagging['oracle_id'] for tagging in record['taggings']}
            cards[id] = found.union(*(cards_with(child) for child in record['child_ids']))
        return cards[id]

    tags = {}
    for record in sorted(records, key=lambda record: record['slug']):
        count = len(cards_with(record['id']))
        if count:
            name = slug(record['label'])
            tags[name] = {
                'description': (record['description'] or '').strip(),
                'aliases': sorted({record['slug'], *map(slug, record['aliases'])} - {name}),
                'cards': count,
            }
    with open(DESCRIPTIONS_FILE, encoding='utf-8') as f:
        ours = json.load(f)
    for name, tag in tags.items():
        tag['description'] = tag['description'] or ours.get(name, '')
    return tags


def _read() -> tuple[dict | None, float]:
    try:
        with open(TAGS_FILE, encoding='utf-8') as f:
            return json.load(f), time.time() - os.path.getmtime(TAGS_FILE)
    except (FileNotFoundError, ValueError):
        return None, 0


def _write(tags: dict) -> None:
    with open(TAGS_FILE + '.new', 'w', encoding='utf-8') as f:
        json.dump(tags, f, ensure_ascii=False, indent=1)
    os.replace(TAGS_FILE + '.new', TAGS_FILE)
