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
1. Start the app with `python -m frontend.app` and open http://127.0.0.1:5000.
2. Add your decks on the Decks page. They are saved to deck_queries.yaml, which is not part of the repository. deck_queries.example.yaml shows what it can contain.
3. Tick the sets you are interested in and click "Check sets". Tokens, promos and other extras are hidden from the list until you tick "Show tokens, promos & extras". The arrow next to a set opens it on Scryfall.
   To check only some of your decks, open "Decks" under the list of sets and tick them. With none ticked, they are all checked.
4. Each deck fills in with its relevant cards as they arrive. Card images link to the corresponding Scryfall page in a new tab. Once you scroll down, "Decks" in the corner takes you to any other deck. The selected sets are part of the URL, so results can be bookmarked. Going to another page and back with the "Sets" link keeps your place, including selected cards; the "MTG Set Checker" title starts afresh.
5. Tick "Select" on cards you want to keep. Each deck builds a list of its selected cards, which you can copy and paste into Archidekt's deck editor.

Searches are spaced out to respect [Scryfall's rate limits](https://scryfall.com/docs/api/rate-limits), so the first check of a set takes about half a second per deck. Results are then cached for an hour.

## Best fit
A card only has to match one of a deck's rules to be found. "Best fit" puts the ones that match the most rules first, counting rules for more if few cards in the deck's colours match them. It's how well a card fits the deck, not how strong it is. Hover over a card to see which rules it matches. The details and tags of every card are downloaded from Scryfall once a week for this, which takes about half a minute.

## All sets
"All matches" next to a deck on the Decks page shows every card from any set that suits it, which is handy for a new deck. The most popular cards in Commander come first, or you can switch to the best fit or the newest. Best fit has to find every card before it can show any, so it takes longer for decks with thousands of them. More cards load as you scroll. Selected cards are kept until you close the tab.

## Themes
A deck can have a theme: a line about what it's going for, such as "Sea monsters rising from the deep". You can edit it in the deck editor, or where it's shown on the results pages. It's saved as `theme` in the deck file and doesn't change what is searched for.

## Archidekt
"Find on Archidekt" on the Decks page lists a user's public Archidekt decks and which of your decks they are linked to. You can link the rest to decks you already have, all in one go, or add them as new decks with the name and colours filled in. "Compare decks", under "Suggest rules" in the editor, offers the creature types and Scryfall tags that set a linked deck apart from your others. In the results, a linked deck has a link to its Archidekt page, and cards it already contains are faded and labelled. The username is remembered in config.yaml. This only reads from Archidekt, using an unofficial API that could change.

## AI suggestions
If [Claude Code](https://code.claude.com/docs) is installed and logged in, "Suggest rules" in the editor can ask Claude too. It's off until you tick "Use AI suggestions", which is remembered in config.yaml. "Ask Claude" then works out what a deck is trying to do from its linked Archidekt deck, or from its commander if the deck is named after it, and suggests rules, with a reason and the number of matching cards for each. It goes by the deck's theme too, if it has one, or you can use its summary as the theme. If the theme has a look to it, it suggests art tags too. Nothing is added until you click "Add". Each request sends the decklist, the deck's rules and its theme to Claude, and uses your own Claude plan. Claude is run without access to any tools or files.

## Deck queries
The Decks page lets you add, edit and delete decks with a form, a plain Scryfall search or YAML. You can look at a deck in any of the three, but changes need saving before you switch. The form can show colours, one list of alternatives and exclusions, including in a search. Preview shows what a deck matches before you save it. Card types, keywords, tags, art tags and card names are suggested as you type them. Art tags find cards by what can be seen in their art, like `dragon`. Tags and keywords that don't exist are pointed out, and in the deck list and results. "Fix spelling" corrects them. They are checked against records of every Scryfall tag and keyword, scryfall_tags.json, scryfall_art_tags.json and scryfall_keywords.json, which are downloaded once a week, as are the lists of types and names. Scryfall describes about a third of its card tags; tag_descriptions.json has descriptions for the rest, and keyword_descriptions.json has them for the keywords. Decks are saved to deck_queries.yaml, changing only the lines of the deck you edited. Comments inside that deck are lost.

You can also edit the file by hand. Each deck is either a set of fields, where a card needs to match any one of them:
```yaml
Gornog, the Red Reaper:
  commander: red          # colours the deck can play
  type: warrior
  oracle: [coward, menace]
  exclude:                # never show cards matching any of these
    type: wall
```
or a plain [Scryfall search](https://scryfall.com/docs/syntax):
```yaml
Gornog, the Red Reaper: commander:r (t:warrior or o:coward) -t:wall
```
Add `archidekt: <deck ID>` to link a deck to Archidekt. The ID is the number in the deck's URL. To link a deck that uses a plain search, write the search under `search`:
```yaml
Gornog, the Red Reaper:
  archidekt: 1234567
  search: commander:r (t:warrior or o:coward) -t:wall
```
`keyword` finds cards that have an ability, while `oracle` also finds cards that only mention it. Fields can be anything that Scryfall can search by. Use `all` to group conditions that must all match, and `any` inside it for alternatives.

Run the tests with `python -m unittest`.
