const $ = (id) => document.getElementById(id);

/* What this page looked like when it was last left, if it was showing the same sets */
const saved = JSON.parse(sessionStorage.getItem('sets'));
const previous = saved?.search === location.search ? saved : null;

/* Set picker */
const setRows = [...document.querySelectorAll('.set')];
const checkbox = (row) => row.querySelector('input');

function filterSets() {
  const terms = $('set-filter').value.toLowerCase().split(/\s+/).filter(Boolean);
  const showExtras = $('show-extras').checked;
  let visible = 0;

  for (const row of setRows) {
    const matches = terms.every((term) => row.dataset.search.includes(term));
    const allowed = showExtras || !('extra' in row.dataset) || checkbox(row).checked;
    row.hidden = !(matches && allowed);
    if (!row.hidden) visible++;
  }
  $('no-sets').hidden = visible > 0;
}

/* Decks to check, which is all of them if none are ticked */
const deckBoxes = [...document.querySelectorAll('#deck-choices input')];
const tickedDecks = () => deckBoxes.filter((box) => box.checked);

function updateActions() {
  const count = setRows.filter((row) => checkbox(row).checked).length;
  $('submit').disabled = count === 0;
  $('submit').textContent = count ? `Check ${plural(count, 'set')}` : 'Check sets';
  const decks = tickedDecks().length;
  if (deckBoxes.length) $('deck-count').textContent = decks ? `${decks} of ${deckBoxes.length}` : `all ${deckBoxes.length}`;
  $('clear').disabled = count === 0 && decks === 0;
}

$('set-filter').addEventListener('input', filterSets);
$('set-filter').addEventListener('keydown', (event) => {
  if (event.key === 'Enter') event.preventDefault();
});
$('show-extras').addEventListener('change', filterSets);
$('set-list').addEventListener('change', updateActions);
$('deck-choices')?.addEventListener('change', updateActions);
$('clear').addEventListener('click', () => {
  for (const row of setRows) checkbox(row).checked = false;
  for (const box of deckBoxes) box.checked = false;
  filterSets();
  updateActions();
});

if (previous) {
  $('set-filter').value = previous.filter;
  $('show-extras').checked = previous.extras;
  for (const row of setRows) checkbox(row).checked = previous.sets.includes(checkbox(row).value);
  if (previous.decks) {
    for (const box of deckBoxes) box.checked = previous.decks.includes(box.value);
    if (deckBoxes.length) $('deck-picker').open = previous.decksOpen;
  }
}
filterSets();
updateActions();
if (previous) $('set-list').scrollTop = previous.listScroll;

/* Results: decks load one at a time to stay within Scryfall's rate limit */
const results = $('results');

function fetchDeck(name) {
  const params = new URLSearchParams({ name });
  for (const code of new URLSearchParams(location.search).getAll('set')) params.append('set', code);
  return fetchCards(`${results.dataset.url}?${params}`, $('status'));
}

function showDeck(section, countText) {
  section.querySelector('.count').textContent = countText;
  section.hidden = false;

  const link = document.createElement('a');
  link.href = `#${section.id}`;
  link.title = section.dataset.name;
  const strip = section.querySelector('.colour-strip')?.cloneNode(true) ?? document.createElement('span');
  const name = document.createElement('span');
  name.className = 'deck-nav-name';
  name.textContent = section.dataset.name;
  const count = document.createElement('span');
  count.textContent = countText;
  link.append(strip, name, ' ', count);
  $('deck-nav').append(link);
  $('jump-list').append(link.cloneNode(true));
  $('jump').hidden = $('jump-list').children.length < 2;
}

async function loadDecks() {
  // Runs alongside the searches, one deck at a time
  let marking = Promise.resolve();

  const sections = [...results.querySelectorAll('.deck')];
  const empty = [];
  let total = 0;
  let matched = 0;
  let failed = 0;

  for (const [i, section] of sections.entries()) {
    $('status').textContent = `Checking ${section.dataset.name} (${i + 1} of ${sections.length})`;
    try {
      const { count, html, warnings, misspelled } = await fetchDeck(section.dataset.name);
      if (count || warnings.length || misspelled.length) {
        section.querySelector('.cards').innerHTML = html;
        sortCards(section);
        restoreCards(section);
        showWarnings(section.querySelector('.warnings'), warnings, misspelled,
          (item, button) => fixSavedSpelling(section.dataset.name, item, button));
        showDeck(section, String(count));
      }
      if (count) {
        total += count;
        matched++;
        if (section.dataset.archidekt) marking = marking.then(async () => markOwnedCards(section, await fetchPlaces(section)));
      } else if (!warnings.length && !misspelled.length) {
        empty.push(section.dataset.name);
      }
    } catch (error) {
      const message = document.createElement('li');
      message.className = 'deck-error';
      message.textContent = `This deck couldn't be checked. ${error.message}`;
      section.querySelector('.cards').replaceChildren(message);
      showDeck(section, 'error');
      failed++;
    }
    $('progress').value = i + 1;
  }

  $('progress').hidden = true;
  $('status').textContent = `${total} matching ${total === 1 ? 'card' : 'cards'}`
    + ` across ${plural(matched, 'deck')}`
    + (failed ? `. ${plural(failed, 'deck')} couldn't be checked` : '');
  if (empty.length) {
    $('empty-decks').textContent = `No new cards for: ${empty.join('; ')}`;
    $('empty-decks').hidden = false;
  }
}

/* The order of the cards, which is remembered */
let order = localStorage.getItem('order') === 'rarity' ? 'rarity' : 'fit';

function sortCards(section) {
  const cards = [...section.querySelectorAll('.card')];
  section.querySelector('.cards').append(...cards.sort((a, b) => a.dataset[order] - b.dataset[order]));
}

function showOrder() {
  for (const button of $('orders').children) button.setAttribute('aria-pressed', button.value === order);
}

function updateCardList(section) {
  showCardList(section, selectedCards(section).map((input) => input.value));
}

function restoreCards(section) {
  const values = previous?.cards[section.dataset.name] ?? [];
  for (const input of section.querySelectorAll('.pick input')) input.checked = values.includes(input.value);
  section.dataset.loaded = '';
  updateCardList(section);
}

/* In the jump list, mark the last deck to have reached the top of the page */
function markCurrentDeck() {
  const top = document.querySelector('.site-header').offsetHeight + 60;
  const links = [...$('jump-list').children];
  const current = links.findLast((link) => document.querySelector(link.hash).getBoundingClientRect().top < top);
  for (const link of links) {
    if (link === current) link.setAttribute('aria-current', 'true');
    else link.removeAttribute('aria-current');
  }
  return current;
}

if (results) {
  showOrder();
  $('orders').addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    order = button.value;
    localStorage.setItem('order', order);
    showOrder();
    for (const section of results.querySelectorAll('.deck')) if (section.querySelector('.card')) sortCards(section);
  });
  for (const list of [$('deck-nav'), $('jump-list')]) {
    list.addEventListener('click', (event) => {
      const link = event.target.closest('a');
      if (!link) return;
      document.querySelector(link.hash).open = true;
      if (list === $('jump-list')) list.hidePopover();
    });
  }
  $('jump-list').addEventListener('toggle', (event) => {
    if (event.newState === 'open') markCurrentDeck()?.scrollIntoView({ block: 'nearest' });
  });
  window.addEventListener('scroll', () => {
    if ($('corner').hidden) $('jump-list').hidePopover();
    else if ($('jump-list').matches(':popover-open')) markCurrentDeck();
  }, { passive: true });

  results.addEventListener('change', (event) => {
    if (event.target.matches('.pick input')) updateCardList(event.target.closest('.deck'));
  });
  results.addEventListener('click', (event) => {
    const button = event.target.closest('.clear-cards');
    if (!button) return;
    const section = button.closest('.deck');
    for (const input of selectedCards(section)) input.checked = false;
    updateCardList(section);
  });
  loadDecks().then(() => {
    // Leave the page where it is if it has been scrolled in the meantime
    if (previous && window.scrollY === 0) window.scrollTo(0, previous.scroll);
  });
}

window.addEventListener('pagehide', () => {
  const cards = {};
  for (const section of document.querySelectorAll('.deck')) {
    const { name } = section.dataset;
    // Decks that never loaded keep the cards that were selected before
    cards[name] = 'loaded' in section.dataset
      ? selectedCards(section).map((input) => input.value)
      : previous?.cards[name] ?? [];
  }
  sessionStorage.setItem('sets', JSON.stringify({
    search: location.search,
    filter: $('set-filter').value,
    extras: $('show-extras').checked,
    sets: setRows.map(checkbox).filter((box) => box.checked).map((box) => box.value),
    decks: tickedDecks().map((box) => box.value),
    decksOpen: Boolean($('deck-picker')?.open),
    listScroll: $('set-list').scrollTop,
    scroll: window.scrollY,
    cards,
  }));
});
