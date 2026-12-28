"""Find misspelled tags and keywords in decks. Scryfall ignores them, silently in the case of tags."""
from src import keywords, tags
from src import mtg_set_checker as checker

RECORDS = {
    'otag': (tags.oracle, 'No cards have the tag "{}".'),
    'art': (tags.art, 'No art has the tag "{}".'),
    'keyword': (keywords, 'There is no keyword "{}".'),
}


def misspelled(deck: dict | str, headers: dict) -> list[dict]:
    """The tags and keywords in a deck's query that don't exist, with corrections."""
    found = []
    for field, (record, problem) in RECORDS.items():
        terms = checker.find_terms(deck, field)
        if not terms or not record.load(headers):
            continue  # with no record, each one would need its own search
        for text in terms:
            try:
                if record.exists(text, headers):
                    continue
            except checker.ScryfallError:
                continue  # can't be sure, so say nothing
            suggestion = record.closest(text, headers)
            advice = f'Did you mean "{suggestion}"?' if suggestion else 'Check its spelling.'
            found.append({
                'field': field, 'text': text, 'suggestion': suggestion, 'message': f'{problem.format(text)} {advice}'})
    return found


def closest(field: str, text: str, headers: dict) -> str | None:
    return RECORDS[field][0].closest(text, headers) if field in RECORDS else None
