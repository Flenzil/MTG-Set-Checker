"""Something downloaded from Scryfall when first needed and then once a week.

If it can't be downloaded, an older copy is used, or nothing if there isn't one.
"""
import gzip
import io
import json
import os
import threading
import time

import requests

from src import mtg_set_checker as checker

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_AGE_SECONDS = 7 * 24 * 60 * 60
RETRY_SECONDS = 10 * 60


def bulk_data(kind: str, headers: dict):
    """Everything in one of Scryfall's bulk data files, one at a time as some are large."""
    files = checker._request(f'{checker.API}/bulk-data', headers)['data']
    url = next((file['jsonl_download_uri'] for file in files if file['type'] == kind), None)
    if not url:
        raise ValueError(f'Scryfall has no {kind} file.')
    response = requests.get(url, headers=headers, timeout=60)
    response.raise_for_status()
    with gzip.open(io.BytesIO(response.content), 'rt', encoding='utf-8') as lines:
        for line in lines:
            if line.strip():
                yield json.loads(line)


class Record:
    def __init__(self, filename: str, download):
        self.path = os.path.join(BASE_DIR, filename)
        self.download = download
        self.data = None
        self.check_after = 0.0
        self.lock = threading.Lock()

    def load(self, headers: dict) -> dict | list:
        with self.lock:
            if self.data is not None and time.time() < self.check_after:
                return self.data

            saved, age = self._read()
            if saved is not None and age < MAX_AGE_SECONDS:
                self.data, self.check_after = saved, time.time() + MAX_AGE_SECONDS - age
                return self.data
            try:
                self.data = self.download(headers)
                self._write()
                self.check_after = time.time() + MAX_AGE_SECONDS
            except (checker.ScryfallError, requests.RequestException, OSError, ValueError, KeyError, StopIteration):
                self.data = saved or {}
                self.check_after = time.time() + RETRY_SECONDS
            return self.data

    def _read(self) -> tuple[dict | list | None, float]:
        try:
            with open(self.path, encoding='utf-8') as f:
                return json.load(f), time.time() - os.path.getmtime(self.path)
        except (FileNotFoundError, ValueError):
            return None, 0

    def _write(self) -> None:
        with open(self.path + '.new', 'w', encoding='utf-8') as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(self.path + '.new', self.path)
