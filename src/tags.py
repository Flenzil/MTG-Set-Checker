"""A record of every card tag on Scryfall, from its official bulk data."""
import difflib
import gzip
import json
import os
import re

import requests

from src import mtg_set_checker as checker
from src.record import BASE_DIR, Record

# Written for the tags that Scryfall doesn't describe
DESCRIPTIONS_FILE = os.path.join(BASE_DIR, 'tag_descriptions.json')


def slug(tag: str) -> str:
    """Write a tag's name the way searches do: 'gains +1/+1 counters' is 'gains-pp-counters'."""
    tag = tag.lower().replace('+1/+1', 'pp').replace('-1/-1', 'mm').replace("'", '')
    return re.sub(r'[^a-z0-9]+', '-', tag).strip('-')


class TagList:
    """Every tag of one kind."""

    def __init__(self, kind: str, filename: str):
        self.kind = kind
        self.record = Record(filename, self._download)

    def load(self, headers: dict) -> dict[str, dict]:
        """Every tag that any card has, by name. Each has a description, other names and a card count."""
        return self.record.load(headers)

    def exists(self, tag: str, headers: dict) -> bool:
        """Whether any card has a tag. Ones that aren't on record are looked up, in case they're new."""
        name = '-'.join(tag.lower().split())  # Scryfall allows either
        return name in _names(self.load(headers)) or checker.tag_exists(tag, headers)

    def search(self, text: str, headers: dict) -> list[dict]:
        """Tags to suggest for one that's partly typed: best matches first, then the most used."""
        ends_word = text.endswith(('-', ' '))
        text = slug(text)
        if not text:
            return []
        if ends_word:
            text += '-'  # so 'counter-' doesn't match 'counterspell'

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
        for name, tag in self.load(headers).items():
            ranks = [r for r in map(rank, (name, *tag['aliases'])) if r is not None]
            if ranks:
                matches.append((min(ranks), -tag['cards'], name))
        return [{'name': name, **self.describe(name, headers)} for _, _, name in sorted(matches)]

    def describe(self, tag: str, headers: dict) -> dict:
        """A tag's description, as plain text, and how many cards have it. Empty if it isn't on record."""
        name = '-'.join(tag.lower().split())
        tags = self.load(headers)
        record = tags.get(name) or next((tag for tag in tags.values() if name in tag['aliases']), None)
        if not record:
            return {}
        text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', record['description'])  # links
        text = re.sub(r'(\*{1,2})(\S(?:.*?\S)?)\1', r'\2', text)  # italics and bold
        return {'description': text, 'cards': record['cards']}

    def closest(self, tag: str, headers: dict) -> str | None:
        """The most similar tag, for fixing typos."""
        matches = difflib.get_close_matches(slug(tag), _names(self.load(headers)), n=1, cutoff=0.8)
        return matches[0] if matches else None

    def _download(self, headers: dict) -> dict[str, dict]:
        files = checker._request(f'{checker.API}/bulk-data', headers)['data']
        url = next(file['jsonl_download_uri'] for file in files if file['type'] == self.kind)
        response = requests.get(url, headers=headers, timeout=60)
        response.raise_for_status()
        lines = gzip.decompress(response.content).decode().splitlines()
        return _summarise([json.loads(line) for line in lines if line.strip()])


def _names(tags: dict[str, dict]) -> set[str]:
    return set(tags).union(*(tag['aliases'] for tag in tags.values()))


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


oracle = TagList('oracle_tags', 'scryfall_tags.json')
