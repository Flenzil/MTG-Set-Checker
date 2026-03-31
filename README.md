# MTG Set Checker
A simple Flask project that allows you to define Scryfall queries for your decks and then displays the results of those queries via the Scryfall API.

# Requirements
- `python 3.10.12+`
- `flask 3.1.3+`
- `requests 2.33.1+`
- `aiohttp 3.12.14+`
- `asyncio 4.0.0+`

Install dependencies with:
```
pip install -r requirements.txt
```


## Usage
1. Populate deck_queries.json with your decks and the Scryfall queries that you are interested in
2. Select the sets (shift-select for multiple) you are interested in via the webUI and click submit.
3. Card images for relevant cards should appear for each of your decks. Card images hyperlink to the corresponding Scryfall page in a new tab.
