const $ = (id) => document.getElementById(id);
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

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

filterSets();
updateActions();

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

async function loadDecks() {
  const sections = [...results.querySelectorAll('.deck')];
  const empty = [];
  let total = 0;
  let matched = 0;
  let failed = 0;

  for (const [i, section] of sections.entries()) {
    $('status').textContent = `Checking ${section.dataset.name} (${i + 1} of ${sections.length})`;
    try {
      const { count, html } = await fetchDeck(section.dataset.name);
      if (count) {
        section.querySelector('.cards').innerHTML = html;
        showDeck(section, String(count));
        total += count;
        matched++;
      } else {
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

if (results) {
  results.addEventListener('click', (event) => {
    const button = event.target.closest('.flip');
    if (!button) return;
    for (const img of button.parentElement.querySelectorAll('img')) img.hidden = !img.hidden;
  });
  loadDecks();
}
