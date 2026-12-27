from flask import Flask, jsonify, render_template, request
import os
from src import mtg_set_checker as checker

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HEADERS = {"User-Agent": "MTGSetChecker/1.0", "Accept": "application/json"}

# Set types that rarely contain new cards, hidden from the list by default
EXTRA_SET_TYPES = {'token', 'promo', 'memorabilia', 'minigame', 'alchemy', 'treasure_chest', 'vanguard'}

app = Flask(__name__, template_folder=os.path.join(BASE_DIR, 'templates'))
app.debug = True


@app.route('/')
def index():
    error = None
    try:
        sets = checker.get_sets(HEADERS)
    except checker.ScryfallError as e:
        sets, error = [], str(e)

    codes = set(request.args.getlist('set'))
    selected = [s for s in sets if s['code'] in codes]

    return render_template(
        'index.html',
        sets=sets,
        selected=selected,
        selected_codes=[s['code'] for s in selected],
        decks=list(checker.load_decks()),
        extra_types=EXTRA_SET_TYPES,
        error=error,
    )


@app.route('/deck')
def deck():
    """Cards for a single deck, as JSON containing rendered HTML."""
    decks = checker.load_decks()
    name = request.args.get('name')
    codes = request.args.getlist('set')
    if name not in decks or not codes:
        return jsonify(error='Unknown deck or no sets selected.'), 400

    try:
        result = checker.get_deck_cards(decks[name], codes, HEADERS)
    except checker.RateLimited as e:
        return jsonify(error=str(e), retry_after=e.retry_after), 429
    except checker.ScryfallError as e:
        return jsonify(error=str(e)), 502

    return jsonify(
        count=len(result['cards']),
        html=render_template('cards.html', cards=result['cards']),
        warnings=result['warnings'],
    )


if __name__ == '__main__':
    app.run(debug=True)
