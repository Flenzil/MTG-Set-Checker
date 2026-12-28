const editor = document.getElementById('editor');
const message = document.getElementById('message');
const field = (name) => editor.elements[name];

function showMessage(text) {
  message.textContent = text;
  message.hidden = !text;
  if (text) message.scrollIntoView({ block: 'nearest' });
}

/* Form, search and YAML are three views of the same deck. Switching view brings
   the others up to date, but only after an edit, so just looking changes nothing. */
let mode = field('mode').value;
let staleViews = 'edited' in editor.dataset;
let unsaved = staleViews;

function showMode(next) {
  mode = next;
  field('mode').value = next;
  for (const pane of editor.querySelectorAll('.pane')) pane.hidden = pane.dataset.mode !== next;
  for (const hint of editor.querySelectorAll('#suggestions [data-for]')) hint.hidden = hint.dataset.for !== next;
  checkSpelling();
}

function fillViews(values) {
  for (const box of editor.querySelectorAll('[name="colour"]')) box.checked = values.colours.includes(box.value);
  for (const part of ['match', 'exclude']) {
    for (const [name, text] of Object.entries(values[part])) field(`${part}-${name}`).value = text;
  }
  field('search').value = values.search;
  field('yaml').value = values.yaml;
  field('archidekt').value = values.archidekt;
  field('simple').value = values.simple;
}

async function switchMode(next) {
  const previous = mode;
  // Submit the view being left, not the one being opened
  field('mode').value = previous;
  showMessage('');

  if (staleViews) {
    try {
      const response = await fetch(editor.dataset.convert, { method: 'POST', body: new FormData(editor) });
      const values = await response.json();
      if (!response.ok) throw new Error(values.error);
      fillViews(values);
      staleViews = false;
    } catch (error) {
      showDialog({ title: "Can't change view yet", text: error.message });
      return;
    }
  }
  if (next === 'form' && field('simple').value === 'false') {
    showDialog({
      title: "The form can't show this deck",
      text: 'It has rules that are too detailed for the form. You can keep editing it as a search or YAML.',
    });
    return;
  }
  showMode(next);
}

editor.addEventListener('input', (event) => {
  if (event.target.name === 'mode') return;
  unsaved = true;
  if (event.target.name !== 'name') staleViews = true;
});
editor.addEventListener('change', (event) => {
  if (event.target.name === 'mode') switchMode(event.target.value);
});
editor.addEventListener('submit', () => { unsaved = false; });

// Closing or refreshing the tab can only show the browser's own warning
window.addEventListener('beforeunload', (event) => {
  if (unsaved) event.preventDefault();
});

document.addEventListener('click', async (event) => {
  const link = event.target.closest('a[href]');
  const opensElsewhere = event.ctrlKey || event.metaKey || event.shiftKey || link?.target === '_blank';
  if (!unsaved || !link || opensElsewhere) return;

  event.preventDefault();
  const leave = await showDialog({
    title: 'Leave without saving?',
    text: "Your changes to this deck haven't been saved.",
    confirm: 'Leave',
    cancel: 'Keep editing',
  });
  if (leave) {
    unsaved = false;
    location.href = link.href;
  }
});

async function lookUpTag(name) {
  const response = await fetch(`${editor.dataset.tags}?${new URLSearchParams({ name })}`);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

/* Suggestions */
const SUGGESTED_TAGS = 12;
const suggestButton = document.getElementById('suggest');
const suggestStatus = document.getElementById('suggest-status');
const lines = (name) => field(name).value.split('\n').map((line) => line.trim().toLowerCase()).filter(Boolean);

/* Whether a rule is already in the view being edited */
function hasRule(name, value) {
  if (mode !== 'form') return field(mode).value.toLowerCase().split(/[^\w-]+/).includes(value);
  return lines(`match-${name}`).includes(value) || lines(`exclude-${name}`).includes(value);
}

async function addRule(name, value) {
  const box = field(mode === 'form' ? `match-${name}` : mode);
  if (mode !== 'form') {
    const body = new FormData(editor);
    body.set('rule-field', name);
    body.set('rule-value', value);
    const response = await fetch(editor.dataset.addRule, { method: 'POST', body });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    box.value = data.text;
  } else if (!lines(`match-${name}`).includes(value)) {
    box.value = [box.value.trimEnd(), value].filter(Boolean).join('\n');
  }
  box.dispatchEvent(new Event('input', { bubbles: true }));
}

function addSuggestion(name, { value, count }, about = []) {
  const group = editor.querySelector(`.suggestion-group[data-field="${name}"]`);
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = `+ ${value} (${count})`;
  addTooltip(button, [...about, `${countCards(count)} in this deck.`]);
  button.addEventListener('click', async () => {
    // One at a time, as each addition builds on the last
    const buttons = editor.querySelectorAll('.suggestions button');
    for (const other of buttons) other.disabled = true;
    try {
      await addRule(name, value);
      button.remove();
      showMessage('');
    } catch (error) {
      showMessage(error.message);
    }
    for (const other of buttons) other.disabled = false;
    group.hidden = !group.querySelector('button');
  });
  group.querySelector('.suggestions').append(button);
  group.hidden = false;
}

async function suggestRules() {
  if (!field('archidekt').value.trim()) {
    suggestStatus.textContent = 'Fill in the Archidekt deck at the top first.';
    return;
  }
  for (const group of editor.querySelectorAll('.suggestion-group')) {
    group.querySelector('.suggestions').replaceChildren();
    group.hidden = true;
  }
  suggestButton.disabled = true;
  suggestStatus.textContent = 'Comparing with your other decks. This takes longer the first time.';

  try {
    const response = await fetch(`${editor.dataset.suggestions}?${new URLSearchParams({ id: field('archidekt').value.trim() })}`);
    const found = await response.json();
    if (!response.ok) throw new Error(found.error);
    const isNew = (name) => ({ value }) => !hasRule(name, value);

    const types = found.type.filter(isNew('type'));
    for (const type of types) addSuggestion('type', type);

    // Only offer tags that Scryfall knows
    suggestStatus.textContent = 'Checking tags with Scryfall.';
    let shown = 0;
    for (const tag of found.otag.filter(isNew('otag'))) {
      if (shown === SUGGESTED_TAGS) break;
      const found = await lookUpTag(tag.value);
      if (found.exists) {
        addSuggestion('otag', tag, aboutTag(found));
        shown++;
      }
    }
    suggestStatus.textContent = types.length + shown
      ? 'Click a suggestion to add it. The number is how many cards in the deck have it.'
      : 'Nothing new stands out in this deck.';
  } catch (error) {
    suggestStatus.textContent = `The suggestions couldn't all be loaded. ${error.message}`;
  } finally {
    suggestButton.disabled = false;
  }
}

suggestButton.addEventListener('click', suggestRules);
// A new deck started from Archidekt has no rules yet, so offer some straight away
if (!field('original').value && field('archidekt').value && mode === 'form') suggestRules();

/* Spelling of tags and keywords, checked when a line is finished or a box is left */
const spellingLists = [...editor.querySelectorAll('.spelling')];
let latestCheck = 0;

async function checkSpelling() {
  const current = ++latestCheck;
  let misspelled;
  try {
    const response = await fetch(editor.dataset.checkSpelling, { method: 'POST', body: new FormData(editor) });
    if (!response.ok) return;
    misspelled = await response.json();
  } catch {
    return; // only a convenience, so not worth interrupting for
  }
  if (current !== latestCheck) return;

  for (const list of spellingLists) {
    const part = list.dataset.box; // match and exclude are in the form, search and yaml have a view each
    const inForm = !field(part);
    const boxFor = (item) => field(inForm ? `${part}-${item.field}` : part);
    const isShown = mode === (inForm ? 'form' : part);
    const found = isShown ? misspelled.filter((item) => findTerms(boxFor(item), item.field, item.text).length) : [];
    showWarnings(list, [], found, (item) => {
      const box = boxFor(item);
      for (const term of findTerms(box, item.field, item.text).reverse()) {
        box.setRangeText(term.write(item.suggestion), term.start, term.end);
      }
      box.dispatchEvent(new Event('input', { bubbles: true }));
      checkSpelling();
    });
  }
}

const checkedBoxes = ['match-otag', 'exclude-otag', 'match-keyword', 'exclude-keyword', 'search', 'yaml'].map(field);
editor.addEventListener('input', (event) => {
  const finishesLine = ['insertLineBreak', 'insertFromPaste'].includes(event.inputType);
  if (finishesLine && checkedBoxes.includes(event.target)) checkSpelling();
});
// Fires on leaving a box that was edited
editor.addEventListener('change', (event) => {
  if (checkedBoxes.includes(event.target)) checkSpelling();
});

addAutocomplete(checkedBoxes, { otag: editor.dataset.searchOtag, keyword: editor.dataset.searchKeyword }, checkSpelling);

/* Preview */
const preview = document.getElementById('preview-results');
const previewStatus = document.getElementById('preview-status');
const previewWarnings = preview.querySelector('.warnings');
let latestPreview = 0;

document.getElementById('preview').addEventListener('click', async () => {
  const current = ++latestPreview;
  showMessage('');
  showWarnings(previewWarnings, [], []);
  preview.querySelector('.cards').replaceChildren();
  previewStatus.textContent = 'Searching';
  preview.hidden = false;

  let data;
  try {
    const response = await fetch(editor.dataset.preview, { method: 'POST', body: new FormData(editor) });
    data = await response.json();
    if (response.status === 429) data.error += ` Try again in ${data.retry_after} seconds.`;
    if (!response.ok) throw new Error(data.error);
  } catch (error) {
    if (current === latestPreview) previewStatus.textContent = error.message;
    return;
  }
  if (current !== latestPreview) return;

  const matches = `${data.total.toLocaleString()} ${data.total === 1 ? 'card matches' : 'cards match'} across all sets`;
  previewStatus.textContent = data.total > data.shown ? `${matches}. Showing the newest ${data.shown}.` : `${matches}.`;
  showWarnings(previewWarnings, data.warnings, []);
  preview.querySelector('.cards').innerHTML = data.html;
});

document.getElementById('delete')?.addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.target;
  const confirmed = await showDialog({
    title: `Delete ${field('original').value}?`,
    text: "It will be removed from your deck file. This can't be undone.",
    confirm: 'Delete deck',
    cancel: 'Keep deck',
  });
  if (confirmed) {
    unsaved = false;
    form.submit();
  }
});

showMode(mode);
