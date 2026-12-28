from src import tags

# Keep tests from downloading the tag record
tags._tags = {}
tags._check_after = float('inf')
