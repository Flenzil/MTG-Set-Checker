const $ = (id) => document.getElementById(id);
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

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

function updateActions() {
  const count = setRows.filter((row) => checkbox(row).checked).length;
  $('submit').disabled = count === 0;
  $('submit').textContent = count ? `Check ${plural(count, 'set')}` : 'Check sets';
  $('clear').disabled = count === 0;
}

$('set-filter').addEventListener('input', filterSets);
$('set-filter').addEventListener('keydown', (event) => {
  if (event.key === 'Enter') event.preventDefault();
});
$('show-extras').addEventListener('change', filterSets);
$('set-list').addEventListener('change', updateActions);
$('clear').addEventListener('click', () => {
  for (const row of setRows) checkbox(row).checked = false;
  filterSets();
  updateActions();
});

if (previous) {
  $('set-filter').value = previous.filter;
  $('show-extras').checked = previous.extras;
  for (const row of setRows) checkbox(row).checked = previous.sets.includes(checkbox(row).value);
}
filterSets();
updateActions();
if (previous) $('set-list').scrollTop = previous.listScroll;

/* Results: decks load one at a time to stay within Scryfall's rate limit */
const results = $('results');
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function fetchDeck(name) {
  const params = new URLSearchParams({ name });
  for (const code of new URLSearchParams(location.search).getAll('set')) params.append('set', code);

  while (true) {
    const response = await fetch(`${results.dataset.url}?${params}`);
    const data = await response.json();
    if (response.status !== 429) {
      if (!response.ok) throw new Error(data.error);
      return data;
    }
    for (let left = data.retry_after; left > 0; left--) {
      $('status').textContent = `Scryfall asked us to slow down. Resuming in ${left}s`;
      await sleep(1000);
    }
  }
}

function showDeck(section, countText) {
  section.querySelector('.count').textContent = countText;
  section.hidden = false;

  const link = document.createElement('a');
  link.href = `#${section.id}`;
  link.textContent = `${section.dataset.name} (${countText})`;
  link.addEventListener('click', () => { section.open = true; });
  $('deck-nav').append(link);
}

/* Label cards that are already in the linked Archidekt deck */
async function markOwnedCards(section) {
  try {
    const response = await fetch(section.dataset.archidekt);
    const places = await response.json();
    if (!response.ok) throw new Error(places.error);

    for (const card of section.querySelectorAll('.card')) {
      if (!Object.hasOwn(places, card.dataset.key)) continue;
      const label = document.createElement('p');
      label.className = 'owned';
      label.textContent = `In ${places[card.dataset.key] ?? 'deck'}`;
      card.classList.add('is-owned');
      card.querySelector('.card-actions').append(label);
    }
  } catch (error) {
    const message = section.querySelector('.archidekt-error');
    message.textContent = `Cards already in this deck aren't marked. ${error.message}`;
    message.hidden = false;
  }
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
        restoreCards(section);
        showWarnings(section.querySelector('.warnings'), warnings, misspelled,
          (item, button) => fixSavedSpelling(section.dataset.name, item, button));
        showDeck(section, String(count));
      }
      if (count) {
        total += count;
        matched++;
        if (section.dataset.archidekt) marking = marking.then(() => markOwnedCards(section));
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

/* Selected cards become a list that can be pasted into Archidekt's deck editor */
const selectedCards = (section) => [...section.querySelectorAll('.pick input:checked')];

function updateCardList(section) {
  const cards = selectedCards(section);
  section.querySelector('.card-list').hidden = cards.length === 0;
  section.querySelector('.card-list textarea').value = cards.map((input) => input.value).join('\n');
  section.querySelector('.copy').textContent = `Copy ${plural(cards.length, 'card')}`;
}

function restoreCards(section) {
  const values = previous?.cards[section.dataset.name] ?? [];
  for (const input of section.querySelectorAll('.pick input')) input.checked = values.includes(input.value);
  section.dataset.loaded = '';
  updateCardList(section);
}

async function copyCardList(section) {
  const list = section.querySelector('.card-list textarea');
  const button = section.querySelector('.copy');
  try {
    await navigator.clipboard.writeText(list.value);
    button.textContent = 'Copied';
  } catch {
    // Clipboard access needs localhost or HTTPS, so leave the text ready to copy by hand
    list.focus();
    list.select();
    button.textContent = 'Press Ctrl+C';
  }
}

if (results) {
  results.addEventListener('change', (event) => {
    if (event.target.matches('.pick input')) updateCardList(event.target.closest('.deck'));
  });
  results.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    const section = button.closest('.deck');

    if (button.matches('.copy')) {
      copyCardList(section);
    } else if (button.matches('.clear-cards')) {
      for (const input of selectedCards(section)) input.checked = false;
      updateCardList(section);
    }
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
    listScroll: $('set-list').scrollTop,
    scroll: window.scrollY,
    cards,
  }));
});
