"""Records of every tag on Scryfall, from its official bulk data.

There are tags for what cards do and for what can be seen in their art.
"""
import difflib
import gzip
import json
import os
import re
import unicodedata

import requests

from src import mtg_set_checker as checker
from src.record import BASE_DIR, Record

# Written for the card tags that Scryfall doesn't describe
DESCRIPTIONS_FILE = os.path.join(BASE_DIR, 'tag_descriptions.json')


def slug(tag: str) -> str:
    """Write a tag's name the way searches do: 'gains +1/+1 counters' is 'gains-pp-counters'."""
    tag = unicodedata.normalize('NFKD', tag).encode('ascii', 'ignore').decode()  # without accents
    tag = tag.lower().replace('+1/+1', 'pp').replace('-1/-1', 'mm').replace("'", '')
    return re.sub(r'[^a-z0-9]+', '-', tag).strip('-')


class TagList:
    """Every tag of one kind.

    field is what it's called in a search, and unit is what has the tags, with
    id_field as its ID in the bulk data.
    """

    def __init__(self, field: str, kind: str, unit: str, id_field: str, filename: str, cards_filename: str,
                 descriptions_file: str | None = None):
        self.field = field
        self.kind = kind
        self.unit = unit
        self.id_field = id_field
        self.descriptions_file = descriptions_file
        self.record = Record(filename, lambda headers: self._summarise(self._download(headers)))
        self.cards_record = Record(cards_filename, lambda headers: self._tags_by_card(self._download(headers)))

    def load(self, headers: dict) -> dict[str, dict]:
        """Every tag in use, by name. Each has a description, other names and how many of the unit have it, as "cards"."""
        return self.record.load(headers)

    def tags_of(self, id: str, headers: dict) -> set[str]:
        """The names of a card's tags, or an artwork's, including the tags above them."""
        return set(self.cards_record.load(headers).get(id, '').split())

    def find(self, tag: str, headers: dict) -> tuple[str, dict] | None:
        """The usual name of a tag and its record, by any of its names."""
        name = '-'.join(tag.lower().split())  # Scryfall allows either
        tags = self.load(headers)
        if name in tags:
            return name, tags[name]
        return next(((usual, tag) for usual, tag in tags.items() if name in tag['aliases']), None)

    def exists(self, tag: str, headers: dict) -> bool:
        """Whether any card has a tag. Ones that aren't on record are looked up, in case they're new."""
        return self.find(tag, headers) is not None or checker.tag_exists(self.field, tag, headers)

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
        """A tag's description, as plain text, and how many of the unit have it. Empty if it isn't on record."""
        found = self.find(tag, headers)
        if not found:
            return {}
        record = found[1]
        text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', record['description'])  # links
        text = re.sub(r'(\*{1,2})(\S(?:.*?\S)?)\1', r'\2', text)  # italics and bold
        return {'description': text, self.unit: record['cards']}

    def closest(self, tag: str, headers: dict) -> str | None:
        """The most similar tag, for fixing typos."""
        matches = difflib.get_close_matches(slug(tag), _names(self.load(headers)), n=1, cutoff=0.8)
        return matches[0] if matches else None

    def _download(self, headers: dict) -> list[dict]:
        files = checker._request(f'{checker.API}/bulk-data', headers)['data']
        url = next(file['jsonl_download_uri'] for file in files if file['type'] == self.kind)
        response = requests.get(url, headers=headers, timeout=60)
        response.raise_for_status()
        lines = gzip.decompress(response.content).decode().splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def _tags_by_card(self, records: list[dict]) -> dict[str, str]:
        """The tags of each card, or artwork, separated by spaces to keep it small."""
        names = {record['id']: slug(record['label']) for record in records}
        parents = {}
        for record in records:
            for child in record['child_ids']:
                parents.setdefault(child, []).append(record['id'])

        cards = {}
        for record in records:
            found, waiting = set(), [record['id']]
            while waiting:
                id = waiting.pop()
                if id not in found:
                    found.add(id)
                    waiting.extend(parents.get(id, []))
            for tagging in record['taggings']:
                cards.setdefault(tagging[self.id_field], set()).update(names[id] for id in found)
        return {card: ' '.join(sorted(tags)) for card, tags in cards.items()}

    def _summarise(self, records: list[dict]) -> dict[str, dict]:
        by_id = {record['id']: record for record in records}
        cards = {}

        def cards_with(id):
            # A tag also covers the cards of the tags beneath it: 'mill' includes 'mill-self'
            if id not in cards:
                cards[id] = set()  # in case tags ever contain each other
                record = by_id.get(id, {'taggings': [], 'child_ids': []})
                found = {tagging[self.id_field] for tagging in record['taggings']}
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
        if self.descriptions_file:
            with open(self.descriptions_file, encoding='utf-8') as f:
                ours = json.load(f)
            for name, tag in tags.items():
                tag['description'] = tag['description'] or ours.get(name, '')
        return tags


def _names(tags: dict[str, dict]) -> set[str]:
    return set(tags).union(*(tag['aliases'] for tag in tags.values()))


oracle = TagList('otag', 'oracle_tags', 'cards', 'oracle_id', 'scryfall_tags.json', 'scryfall_card_tags.json', DESCRIPTIONS_FILE)
art = TagList('art', 'art_tags', 'artworks', 'illustration_id', 'scryfall_art_tags.json', 'scryfall_artwork_tags.json')
