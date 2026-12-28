from src import tags

# Keep tests from downloading the tag record
tags._record.data = {}
tags._record.check_after = float('inf')
