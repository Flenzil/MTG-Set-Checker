from src import keywords, tags

# Keep tests from downloading the records
for record in (tags._record, keywords._record):
    record.data = {}
    record.check_after = float('inf')
