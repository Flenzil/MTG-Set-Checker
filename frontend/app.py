from flask import Flask, abort, jsonify, redirect, render_template, request, url_for
import os
import re
from urllib.parse import urlsplit

from src import archidekt, assistant, card_lists, config, deck_form, deck_store, fit, keywords, spelling, suggestions, tags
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

    decks = checker.load_decks()
    codes = set(request.args.getlist('set'))
    selected = [s for s in sets if s['code'] in codes]
    chosen = [name for name in request.args.getlist('deck') if name in decks]

    return render_template(
        'index.html',
        sets=sets,
        selected=selected,
        selected_codes=[s['code'] for s in selected],
        deck_names=list(decks),
        chosen=chosen,
        # Every deck is checked unless some are chosen
        decks={name: archidekt_id(deck) for name, deck in decks.items() if name in chosen or not chosen},
        colours={name: deck_form.colours(deck) for name, deck in decks.items()},
        themes={name: theme(deck) for name, deck in decks.items()},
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
    # They come in order of rarity, which the page can go back to
    cards = [card | {'rarity_order': i} for i, card in enumerate(result['cards'])]
    result = result | {'cards': fit.rank(cards, decks[name], HEADERS)}
    return jsonify(count=len(result['cards']), **render_cards(decks[name], result))


def render_cards(deck, result):
    """Selectable cards as HTML, and what is wrong with the deck's query."""
    misspelled = spelling.misspelled(deck, HEADERS)
    reported = [f'unknown keyword “{item["text"].lower()}”' for item in misspelled if item['field'] == 'keyword']
    return {
        'html': render_template('cards.html', cards=result['cards'], selectable=True),
        # Scryfall has its own warning for unknown keywords
        'warnings': [text for text in result['warnings'] if not any(r in text.lower() for r in reported)],
        'misspelled': misspelled,
    }


@app.route('/decks')
def decks():
    decks = [
        {
            'name': name,
            'query': checker.get_query(deck),
            'colours': deck_form.colours(deck),
            'archidekt': archidekt_id(deck),
            'theme': theme(deck),
            'misspelled': spelling.misspelled(deck, HEADERS),
        }
        for name, deck in checker.load_decks().items()
    ]
    return render_template('decks.html', decks=decks, saved=request.args.get('saved'))


@app.route('/decks/matches')
def deck_matches():
    """Every card from any set that suits one deck. The cards are loaded by the page."""
    decks = checker.load_decks()
    name = request.args.get('name')
    if name not in decks:
        return redirect(url_for('decks'))
    order = request.args.get('order')
    return render_template(
        'matches.html',
        name=name,
        archidekt_id=archidekt_id(decks[name]),
        colours=deck_form.colours(decks[name]),
        theme=theme(decks[name]),
        order=order if order in checker.ORDERS else 'edhrec',
    )


@app.route('/decks/matches/cards')
def match_cards():
    """One page of a deck's cards from all sets, as JSON containing rendered HTML."""
    decks = checker.load_decks()
    name, order = request.args.get('name'), request.args.get('order')
    page = request.args.get('page', 1, type=int)
    if name not in decks or order not in checker.ORDERS or page < 1:
        return jsonify(error='Unknown deck or order.'), 400

    if order == 'fit':
        result = fit.get_matches(decks[name], page, HEADERS)
        if 'searched' in result:
            return jsonify(result)
    else:
        result = checker.get_matches(decks[name], order, page, HEADERS)
        result = result | {'cards': fit.explain(result['cards'], decks[name], HEADERS)}
    return jsonify(total=result['total'], more=result['more'], **render_cards(decks[name], result))


@app.route('/decks/edit')
def edit_deck():
    """The editor, for a new deck unless a name is given."""
    name = request.args.get('name')
    if name is None:
        return new_deck(request.args.get('archidekt', type=int))

    decks = checker.load_decks()
    if name not in decks:
        return redirect(url_for('decks'))
    values = deck_form.values_from_deck(decks[name])
    view = request.args.get('view')
    if view in ('search', 'yaml') or (view == 'form' and values['simple']):
        values['mode'] = view
    return render_editor(
        values,
        name=name,
        original=name,
        version=deck_store.version(decks[name]),
    )


def new_deck(deck_id):
    """A blank editor, or one started from an Archidekt deck."""
    values = deck_form.blank_values()
    if deck_id is None:
        return render_editor(values)

    values['archidekt'] = str(deck_id)
    try:
        found = archidekt.get_deck(deck_id, HEADERS)
    except archidekt.ArchidektError as e:
        return render_editor(values, error=f'{e} You can still fill in the deck yourself.')
    values['colours'] = found['colours']
    if values['colours']:
        # Show them in the other views too
        values |= deck_form.values_from_deck(deck_form.deck_from_values(values))
    return render_editor(values, name=new_name(found))


def new_name(found):
    """What to call a deck from Archidekt: its commander, unless there's already a deck called that."""
    if found['commander'] and found['commander'] not in checker.load_decks():
        return found['commander']
    return found['name']


@app.route('/decks/edit', methods=['POST'])
def save_deck():
    name = ' '.join(request.form.get('name', '').split())
    original = request.form.get('original') or None
    version = request.form.get('version')
    values = deck_form.values_from_request(request.form)
    try:
        deck = deck_form.keep_fields(deck_form.deck_from_values(values), checker.load_decks().get(original))
        deck_store.save_deck(name, deck, original, version)
    except deck_store.DeckError as e:
        return render_editor(values, name=name, original=original, version=version, error=str(e)), 400
    if request.form.get('view'):
        # Saved in order to carry on in another view
        return redirect(url_for('edit_deck', name=name, view=request.form['view']))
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


@app.route('/decks/theme', methods=['POST'])
def save_theme():
    """Change what a saved deck says it's about."""
    new = deck_form.tidy_theme(request.form.get('theme', ''))
    try:
        deck_store.set_theme(request.form.get('name', ''), new)
    except deck_store.DeckError as e:
        return jsonify(error=str(e)), 400
    return jsonify(theme=new)


@app.route('/decks/form-problem', methods=['POST'])
def form_problem():
    """Why the form can't show the submitted deck, or null if it can."""
    try:
        deck = deck_form.deck_from_values(deck_form.values_from_request(request.form))
        deck_store.check(deck)
    except deck_store.DeckError as e:
        return jsonify(error=str(e)), 400
    return jsonify(deck_form.form_problem(deck))


@app.route('/decks/add-rule', methods=['POST'])
def add_rule():
    """Add a suggested rule to the submitted search or YAML."""
    field, value = request.form.get('rule-field'), request.form.get('rule-value')
    exclude = request.form.get('rule-part') == 'exclude'
    if field not in [name for name, _, _ in deck_form.FIELDS] or not value:
        return jsonify(error='Unknown rule.'), 400
    try:
        values = deck_form.values_from_request(request.form)
        if values['mode'] == 'search':
            add = deck_form.exclude_from_search if exclude else deck_form.add_to_search
            return jsonify(text=add(values['search'], field, value))
        return jsonify(text=deck_form.add_rule(values, field, value, exclude))
    except deck_store.DeckError as e:
        return jsonify(error=str(e)), 400


@app.route('/decks/count-rule', methods=['POST'])
def count_rule():
    """How many cards in the submitted deck's colours match a rule."""
    field, value = request.form.get('rule-field'), request.form.get('rule-value')
    if field not in [name for name, _, _ in deck_form.FIELDS] or not value:
        return jsonify(error='Unknown rule.'), 400
    try:
        deck = deck_form.deck_from_values(deck_form.values_from_request(request.form))
    except deck_store.DeckError as e:
        return jsonify(error=str(e)), 400
    rule = deck_form.rule_in_colours(deck, field, value)
    return jsonify(total=checker.get_matches(rule, 'edhrec', 1, HEADERS)['total'])


@app.route('/decks/ask', methods=['POST'])
def ask_assistant():
    """Rules that Claude suggests for the submitted deck."""
    if not assistant.is_enabled():
        return jsonify(error='AI suggestions are turned off.'), 403
    try:
        values = deck_form.values_from_request(request.form)
        deck_id = deck_form.parse_archidekt(values['archidekt']) if values['archidekt'] else None
        rules = deck_form.deck_from_values(values | {'archidekt': '', 'theme': ''})
        name = ' '.join(request.form.get('name', '').split())
        return jsonify(assistant.suggest(name, deck_id, rules, values['theme'], HEADERS))
    except deck_store.DeckError as e:
        return jsonify(error=str(e)), 400
    except (assistant.AssistantError, archidekt.ArchidektError) as e:
        return jsonify(error=str(e)), 502


@app.route('/settings/ai', methods=['POST'])
def toggle_assistant():
    config.save(ai_suggestions=request.form.get('on') == 'true')
    return '', 204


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
    )


@app.route('/decks/check-spelling', methods=['POST'])
def check_spelling():
    """The misspelled tags and keywords in a deck that is still being edited."""
    values = deck_form.values_from_request(request.form) | {'archidekt': ''}
    try:
        deck = deck_form.deck_from_values(values)
        deck_store.check(deck)
    except deck_store.DeckError:
        return jsonify([])  # unfinished, which is reported on saving
    return jsonify(spelling.misspelled(deck, HEADERS))


@app.route('/decks/fix-spelling', methods=['POST'])
def fix_spelling():
    """Correct a misspelled tag or keyword in the deck file."""
    name, field, text = (request.form.get(key, '') for key in ('name', 'field', 'text'))
    suggestion = spelling.closest(field, text, HEADERS)
    if not suggestion:
        return jsonify(error=f'There is no known correction for "{text}".'), 400
    try:
        deck_store.replace_term(name, field, text, suggestion)
    except deck_store.DeckError as e:
        return jsonify(error=str(e)), 400
    return jsonify(fixed=suggestion)


@app.route('/tags')
def check_tag():
    tag = request.args.get('name', '')
    if not re.fullmatch(r'[\w-]+', tag):
        return jsonify(error='That is not a tag.'), 400
    return jsonify(exists=tags.oracle.exists(tag, HEADERS), **tags.oracle.describe(tag, HEADERS))


@app.route('/tags/search')
def search_tags():
    return jsonify(tags.oracle.search(request.args.get('q', ''), HEADERS))


@app.route('/art-tags/search')
def search_art_tags():
    return jsonify(tags.art.search(request.args.get('q', ''), HEADERS))


@app.route('/keywords/search')
def search_keywords():
    return jsonify(keywords.search(request.args.get('q', ''), HEADERS))


@app.route('/types/search')
def search_types():
    return jsonify(card_lists.search_types(request.args.get('q', ''), HEADERS))


@app.route('/names/search')
def search_names():
    return jsonify(card_lists.search_names(request.args.get('q', ''), HEADERS))


@app.route('/archidekt')
def archidekt_decks():
    return render_archidekt(config.load().get('archidekt_user', ''))


@app.route('/archidekt', methods=['POST'])
def set_archidekt_user():
    username = request.form.get('username', '').strip()
    try:
        archidekt.find_decks(username, HEADERS)
    except archidekt.ArchidektError as e:
        return render_archidekt(username, error=str(e)), 400
    config.save(archidekt_user=username)
    return redirect(url_for('archidekt_decks'))


@app.route('/archidekt/deck')
def archidekt_deck():
    """What to fill in for a new deck that is linked to an Archidekt deck."""
    try:
        found = archidekt.get_deck(deck_form.parse_archidekt(request.args.get('id', '')), HEADERS)
    except deck_store.DeckError as e:
        return jsonify(error=str(e)), 400
    except archidekt.ArchidektError as e:
        return jsonify(error=str(e)), 502
    return jsonify(name=new_name(found), colours=found['colours'])


@app.route('/archidekt/cards')
def archidekt_cards():
    """Where each card in one of our decks is on Archidekt, for marking results."""
    deck_id = archidekt_id(checker.load_decks().get(request.args.get('name')))
    if not deck_id:
        return jsonify(error='This deck is not linked to Archidekt.'), 400
    try:
        return jsonify(archidekt.get_deck(deck_id, HEADERS)['cards'])
    except archidekt.ArchidektError as e:
        return jsonify(error=str(e)), 502


@app.route('/archidekt/suggestions')
def suggest_rules():
    """Creature types and tags that set an Archidekt deck apart from our other decks."""
    try:
        deck_id = deck_form.parse_archidekt(request.args.get('id', ''))
    except deck_store.DeckError as e:
        return jsonify(error=str(e)), 400
    others = [id for id in map(archidekt_id, checker.load_decks().values()) if id]
    try:
        return jsonify(suggestions.suggest(deck_id, others, HEADERS))
    except archidekt.ArchidektError as e:
        return jsonify(error=str(e)), 502


@app.route('/archidekt/link', methods=['POST'])
def link_decks():
    """Link every deck chosen in the list. Fields are named link-<Archidekt ID>."""
    chosen = [
        (name, int(field.removeprefix('link-')))
        for field, name in request.form.items()
        if name and re.fullmatch(r'link-\d+', field)
    ]
    links = dict(chosen)
    try:
        if len(links) < len(chosen):
            raise deck_store.DeckError('Each deck can only be linked to one Archidekt deck.')
        deck_store.link_decks(links)
    except deck_store.DeckError as e:
        return render_archidekt(config.load().get('archidekt_user', ''), error=str(e)), 400
    return redirect(url_for('archidekt_decks'))


def render_archidekt(username, error=None):
    """A user's Archidekt decks, and which of our decks each is linked to."""
    found = []
    if username:
        try:
            found = archidekt.find_decks(username, HEADERS)
        except archidekt.ArchidektError as e:
            error = error or str(e)

    ids = {name: archidekt_id(deck) for name, deck in checker.load_decks().items()}
    linked = {id: name for name, id in ids.items() if id}
    unlinked = [name for name, id in ids.items() if not id]
    guesses = archidekt.guess_matches([deck['name'] for deck in found if deck['id'] not in linked], unlinked)
    found = [
        deck | {'linked': linked.get(deck['id']), 'guess': guesses.get(deck['name'])}
        for deck in found
    ]
    return render_template('archidekt.html', username=username, found=found, unlinked=unlinked, error=error)


app.add_template_filter(archidekt.card_key)


def theme(deck):
    return deck.get('theme') if isinstance(deck, dict) else None


def archidekt_id(deck):
    return deck.get('archidekt') if isinstance(deck, dict) else None


def render_editor(values, name='', original=None, version=None, error=None):
    saved = checker.load_decks().get(original)
    problem = deck_form.form_problem(saved) if saved else None
    return render_template(
        'edit_deck.html',
        values=values,
        name=name,
        original=original,
        version=version,
        error=error,
        saved_as=deck_form.values_from_deck(saved)['mode'] if saved else '',
        saved_problem=problem['text'] if problem else '',
        colours=deck_form.COLOURS,
        fields=deck_form.FIELDS,
        max_theme=deck_form.MAX_THEME,
        ai_available=assistant.is_available(),
        ai_enabled=assistant.is_enabled(),
    )


if __name__ == '__main__':
    app.run(debug=True)
