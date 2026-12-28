from src import card_lists, keywords, tags

# Keep tests from downloading the records
for record in (tags._record, keywords._record, card_lists._types, card_lists._names):
    record.data = {}
    record.check_after = float('inf')
