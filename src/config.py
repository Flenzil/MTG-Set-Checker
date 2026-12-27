"""Personal settings, kept out of the deck file and out of git."""
import os

import yaml

CONFIG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'config.yaml')


def load() -> dict:
    try:
        with open(CONFIG_FILE, encoding='utf-8') as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}


def save(**settings) -> None:
    settings = load() | settings
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        yaml.safe_dump(settings, f, allow_unicode=True)
