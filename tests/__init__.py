import os

from src import all_cards, card_lists, config, keywords, tags

# Keep tests away from the user's own settings
config.CONFIG_FILE = os.devnull

# Keep tests from downloading the records
for record in (tags.oracle.record, tags.oracle.cards_record, tags.art.record, tags.art.cards_record, keywords._record, card_lists._types, card_lists._names, all_cards._record):
    record.data = {}
    record.check_after = float('inf')
