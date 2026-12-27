from flask import Flask, abort, jsonify, redirect, render_template, request, url_for
import os
import re
from urllib.parse import urlsplit

from src import deck_form, deck_store
from src import mtg_set_checker as checker

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HEADERS = {"User-Agent": "MTGSetChecker/1.0", "Accept": "application/json"}

# Set types that rarely contain new cards, hidden from the list by default
EXTRA_SET_TYPES = {'token', 'promo', 'memorabilia', 'minigame', 'alchemy', 'treasure_chest', 'vanguard'}

app = Flask(__name__, template_folder=os.path.join(BASE_DIR, 'templates'))
app.debug = True


@app.before_request
def reject_other_sites():
    """Stop other websites from submitting changes to the deck file."""
    origin = request.headers.get('Origin')
    if request.method == 'POST' and origin and urlsplit(origin).netloc != request.host:
        abort(403)


@app.errorhandler(checker.ScryfallError)
def scryfall_error(e):
    if isinstance(e, checker.RateLimited):
        return jsonify(error=str(e), retry_after=e.retry_after), 429
    return jsonify(error=str(e)), 502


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

    result = checker.get_deck_cards(decks[name], codes, HEADERS)
    return jsonify(
        count=len(result['cards']),
        html=render_template('cards.html', cards=result['cards'], selectable=True),
        warnings=result['warnings'],
    )


@app.route('/decks')
def decks():
    queries = {name: checker.get_query(deck) for name, deck in checker.load_decks().items()}
    return render_template('decks.html', queries=queries, saved=request.args.get('saved'))


@app.route('/decks/edit')
def edit_deck():
    """The editor, for a new deck unless a name is given."""
    name = request.args.get('name')
    if name is None:
        return render_editor(deck_form.blank_values())

    decks = checker.load_decks()
    if name not in decks:
        return redirect(url_for('decks'))
    return render_editor(
        deck_form.values_from_deck(decks[name]),
        name=name,
        original=name,
        version=deck_store.version(decks[name]),
    )


@app.route('/decks/edit', methods=['POST'])
def save_deck():
    name = ' '.join(request.form.get('name', '').split())
    original = request.form.get('original') or None
    version = request.form.get('version')
    values = deck_form.values_from_request(request.form)
    try:
        deck_store.save_deck(name, deck_form.deck_from_values(values), original, version)
    except deck_store.DeckError as e:
        return render_editor(values, name=name, original=original, version=version, error=str(e)), 400
    return redirect(url_for('decks', saved=name))


@app.route('/decks/delete', methods=['POST'])
def delete_deck():
    name = request.form.get('original', '')
    try:
        deck_store.delete_deck(name, request.form.get('version', ''))
    except deck_store.DeckError as e:
        values = deck_form.values_from_request(request.form)
        return render_editor(values, name=name, original=name, version=request.form.get('version'), error=str(e)), 400
    return redirect(url_for('decks'))


@app.route('/decks/convert', methods=['POST'])
def convert_deck():
    """Show the submitted deck in the editor's other formats."""
    try:
        values = deck_form.values_from_request(request.form)
        deck = deck_form.deck_from_values(values)
        if deck is None:
            return jsonify(deck_form.blank_values() | {'archidekt': values['archidekt']})
        deck_store.check(deck)
    except deck_store.DeckError as e:
        return jsonify(error=str(e)), 400
    return jsonify(deck_form.values_from_deck(deck))


@app.route('/decks/preview', methods=['POST'])
def preview_deck():
    try:
        deck = deck_form.deck_from_values(deck_form.values_from_request(request.form))
        deck_store.check(deck)
    except deck_store.DeckError as e:
        return jsonify(error=str(e)), 400

    result = checker.preview_deck(deck, HEADERS)
    return jsonify(
        total=result['total'],
        shown=len(result['cards']),
        html=render_template('cards.html', cards=result['cards']),
        warnings=result['warnings'],
        tags=checker.find_tags(deck),
    )


@app.route('/tags')
def check_tag():
    tag = request.args.get('name', '')
    if not re.fullmatch(r'[\w-]+', tag):
        return jsonify(error='That is not a tag.'), 400
    return jsonify(exists=checker.tag_exists(tag, HEADERS))


def render_editor(values, name='', original=None, version=None, error=None):
    return render_template(
        'edit_deck.html',
        values=values,
        name=name,
        original=original,
        version=version,
        error=error,
        colours=deck_form.COLOURS,
        fields=deck_form.FIELDS,
    )


if __name__ == '__main__':
    app.run(debug=True)
