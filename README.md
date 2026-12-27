# MTG Set Checker
A simple Flask project that allows you to define Scryfall queries for your decks and then displays the results of those queries via the Scryfall API.

# Requirements
- `python 3.10.12+`
- `flask 3.1.3+`
- `requests 2.33.1+`
- `pyyaml 6.0+`

Install dependencies with:
```
pip install -r requirements.txt
```


## Usage
1. Populate deck_queries.yaml with your decks and the Scryfall queries that you are interested in.
2. Start the app with `python -m frontend.app` and open http://127.0.0.1:5000.
3. Tick the sets you are interested in and click "Check sets". Tokens, promos and other extras are hidden from the list until you tick "Show tokens, promos & extras".
4. Each deck fills in with its relevant cards as they arrive. Card images link to the corresponding Scryfall page in a new tab. The selected sets are part of the URL, so results can be bookmarked.
5. Tick "Select" on cards you want to keep. Each deck builds a list of its selected cards, which you can copy and paste into Archidekt's deck editor.

Searches are spaced out to respect [Scryfall's rate limits](https://scryfall.com/docs/api/rate-limits), so the first check of a set takes about half a second per deck. Results are then cached for an hour.
