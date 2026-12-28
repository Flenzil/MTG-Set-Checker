"""Find names that match one that's partly typed."""
import functools
import re
import unicodedata


def best_matches(text: str, names) -> list[str]:
    """The names that contain the text, best matches first. Accents, spaces and punctuation don't matter."""
    # So 'land-' doesn't match 'landfall'
    ended_words = f'-{_dashed(text)}-' if text.endswith(('-', ' ')) else ''
    text = _dashed(text).replace('-', '')
    if not text:
        return []

    matches = []
    for name in names:
        dashed = _dashed(name)
        joined = dashed.replace('-', '')
        if text not in joined or ended_words not in f'-{dashed}':
            continue
        if joined == text:
            rank = 0
        elif joined.startswith(text):
            rank = 1
        elif _starts_a_word(text, dashed):
            rank = 2
        elif len(text) > 2:
            rank = 3
        else:
            continue
        matches.append((rank, dashed, name))
    return [name for _, _, name in sorted(matches)]


def _starts_a_word(text: str, dashed: str) -> bool:
    words = dashed.split('-')
    return any(''.join(words[i:]).startswith(text) for i in range(1, len(words)))


@functools.lru_cache(maxsize=100_000)
def _dashed(name: str) -> str:
    plain = unicodedata.normalize('NFKD', name.lower().replace('æ', 'ae'))
    plain = ''.join(c for c in plain if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', '-', re.sub("['’]", '', plain)).strip('-')
