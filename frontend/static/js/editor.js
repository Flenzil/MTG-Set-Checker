const editor = document.getElementById('editor');
const message = document.getElementById('message');
const field = (name) => editor.elements[name];

function showMessage(text) {
  message.textContent = text;
  message.hidden = !text;
  if (text) message.scrollIntoView({ block: 'nearest' });
}

/* The name, Archidekt deck and theme are shown as text, apart from while they're being edited */
const parts = { details: ['name', 'archidekt'], theme: ['theme'] };
const beforeEditing = {};

function showText() {
  const id = document.getElementById('deck-id');
  if (id) { // there's nothing to show for a new deck
    document.getElementById('title').textContent = field('name').value.trim();
    // After a problem with saving, the boxes start with what wasn't saved
    const changed = 'edited' in editor.dataset || parts.details.some((name) => field(name).value.trim() !== field(name).defaultValue);
    const deck = archidektId() ?? field('archidekt').value.trim();
    id.textContent = `${deck ? `Archidekt deck ${deck}` : 'No Archidekt deck'}${changed ? ' (not saved yet)' : ''}`;
  }
  const theme = field('theme').value.trim();
  document.getElementById('theme-text').textContent = theme;
  document.getElementById('theme-text').hidden = !theme;
  document.querySelector('.pencil[data-reveal="theme"]').hidden = !theme;
  document.getElementById('add-theme').hidden = Boolean(theme);
}

function setEditing(part, on) {
  for (const text of document.querySelectorAll(`[data-until="${part}"]`)) text.hidden = on;
  document.getElementById(`edit-${part}`).hidden = !on;
}

function reveal(part) {
  if (document.getElementById(`edit-${part}`).hidden) beforeEditing[part] = parts[part].map((name) => field(name).value);
  setEditing(part, true);
}

/* Go back to text, keeping the changes to be saved with the rest of the deck, or not */
function conceal(part, keep = true) {
  const boxes = parts[part].map(field);
  if (!keep) boxes.forEach((box, i) => { box.value = beforeEditing[part]?.[i] ?? box.defaultValue; });
  if (!boxes.every((box) => box.reportValidity())) return;
  linkArchidekt();
  showText();
  setEditing(part, false);
  [...document.querySelectorAll(`[data-reveal="${part}"]`)].find((button) => !button.hidden)?.focus();
}

for (const button of document.querySelectorAll('[data-reveal]')) {
  button.addEventListener('click', () => {
    reveal(button.dataset.reveal);
    const box = field(parts[button.dataset.reveal][0]);
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  });
}

for (const button of editor.querySelectorAll('[data-conceal]')) {
  const part = button.dataset.conceal;
  button.addEventListener('click', () => conceal(part));
  document.getElementById(`edit-${part}`).addEventListener('keydown', (event) => {
    if (event.target === button || event.isComposing) return;
    if (event.key === 'Escape') conceal(part, false);
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      conceal(part);
    }
  });
}

/* Sections stay how they were left while this tab is open, apart from in a new deck */
const sections = [...editor.querySelectorAll('details.section')];
const leftOpen = JSON.parse(sessionStorage.getItem('sections')) ?? {};
for (const section of sections) {
  if (field('original').value) section.open = leftOpen[section.id] ?? section.open;
  section.querySelector('summary').addEventListener('click', () => {
    leftOpen[section.id] = !section.open; // it's about to change
    sessionStorage.setItem('sections', JSON.stringify(leftOpen));
  });
}

/* Say what's in each section, as it can't be seen while it's closed */
function updateNotes() {
  const note = (id, text) => { document.querySelector(`#section-${id} .section-note`).textContent = text; };
  const chosen = [...editor.querySelectorAll('[name="colour"]:checked')].map((box) => box.parentElement.textContent.trim());
  note('colours', chosen.join(', ') || 'Any colour');
  for (const part of ['match', 'exclude']) {
    const rules = [...editor.querySelectorAll(`#section-${part} textarea`)]
      .flatMap((box) => box.value.split('\n')).filter((line) => line.trim()).length;
    note(part, rules ? `${rules} ${rules === 1 ? 'rule' : 'rules'}` : 'None');
  }
}

editor.addEventListener('input', updateNotes);
updateNotes();

/* Form, search and YAML are three views of the same saved deck. They can all be
   looked at freely, but once one is edited the others are out of date until it's saved. */
const { savedAs } = editor.dataset; // the view that suits the saved deck, if there is one
let mode = field('mode').value;
let rulesEdited = 'edited' in editor.dataset;
let unsaved = rulesEdited;

function showMode(next) {
  mode = next;
  field('mode').value = next;
  for (const pane of editor.querySelectorAll('.pane')) pane.hidden = pane.dataset.mode !== next;
  for (const hint of editor.querySelectorAll('#suggestions [data-for]')) hint.hidden = hint.dataset.for !== next;
  checkSpelling();
}

const pane = (name) => editor.querySelector(`.pane[data-mode="${name}"]`);
const isBlank = (name) => ![...pane(name).querySelectorAll('textarea, input')]
  .some((box) => (box.type === 'checkbox' ? box.checked : box.value.trim()));

/* Why the form can't show the view being edited, or null if it can */
async function findFormProblem() {
  const response = await fetch(editor.dataset.formProblem, { method: 'POST', body: new FormData(editor) });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

const couldLoseRules = () => mode === 'search' && rulesEdited && ['form', 'yaml'].includes(savedAs);

/* What is lost by saving a deck that had separate rules as a search, if it's about to be */
async function lostBySearch() {
  if (!couldLoseRules()) return '';
  let problem;
  try {
    problem = await findFormProblem();
  } catch {
    return ''; // saving will report it
  }
  if (!problem) return '';
  if (savedAs === 'form') return `The form won't be able to show this deck any more. ${problem.text}`;
  return problem.keeps_yaml ? '' : 'Saving this deck as a search replaces its YAML rules with a single line of text.';
}

async function switchMode(next) {
  // Stay in this view until it's certain
  field('mode').value = mode;
  const keepEditing = 'You can keep editing it as a search or YAML.';

  if (!rulesEdited || (!savedAs && isBlank(mode))) {
    if (next === 'form' && editor.dataset.savedProblem) {
      showDialog({
        title: "The form can't show this deck",
        text: `${editor.dataset.savedProblem} ${keepEditing}`,
      });
      return;
    }
    showMode(next);
    return;
  }

  let problem;
  try {
    problem = await findFormProblem();
  } catch (error) {
    showDialog({ title: "Can't change view yet", text: error.message });
    return;
  }
  if (next === 'form') {
    if (problem?.fixed) {
      const fix = await showDialog({
        title: "The form can't show this deck",
        text: `${problem.text} Adding brackets would fix that: ${problem.fixed}`,
        confirm: 'Add brackets',
        cancel: 'Keep editing',
      });
      if (!fix) return;
      field('search').value = problem.fixed;
      field('search').dispatchEvent(new Event('input', { bubbles: true }));
    } else if (problem) {
      showDialog({ title: "The form can't show this deck", text: `${problem.text} ${keepEditing}` });
      return;
    }
  }

  const lost = next === 'form' ? '' : await lostBySearch();
  const save = await showDialog({
    title: 'Save before changing view?',
    text: ['The other views show the deck as it was last saved.', lost].filter(Boolean).join(' '),
    confirm: 'Save and switch',
    cancel: 'Keep editing',
  });
  if (save) submitEditor(next);
}

/* The ID in the Archidekt box, whether that's an ID or a link */
function archidektId() {
  const text = field('archidekt').value.trim();
  return text.match(/^\d+$/)?.[0] ?? text.match(/archidekt\.com\/decks\/(\d+)/)?.[1];
}

function linkArchidekt() {
  const link = document.getElementById('open-archidekt');
  const id = archidektId();
  link.hidden = !id;
  if (id) link.href = `https://archidekt.com/decks/${id}`;
}

field('archidekt').addEventListener('input', linkArchidekt);
linkArchidekt();
showText();

/* Fill in a new deck's name and colours from Archidekt, unless they already have been */
let filledName = '';
let filledColours = '';
let latestFill = 0;

async function fillFromArchidekt() {
  const current = ++latestFill;
  if (field('original').value || document.getElementById('open-archidekt').hidden) return;
  let found;
  try {
    const id = field('archidekt').value.trim();
    const response = await fetch(`${editor.dataset.archidektDeck}?${new URLSearchParams({ id })}`);
    if (!response.ok) return;
    found = await response.json();
  } catch {
    return; // only a convenience, so not worth interrupting for
  }
  if (current !== latestFill) return;

  // Ones that came from another link can be replaced
  if ([filledName, ''].includes(field('name').value.trim())) {
    field('name').value = found.name;
    filledName = found.name;
  }
  const colours = [...editor.querySelectorAll('[name="colour"]')];
  const chosen = colours.filter((box) => box.checked).map((box) => box.value).join();
  if (mode === 'form' && ['', filledColours].includes(chosen)) {
    for (const box of colours) box.checked = found.colours.includes(box.value);
    filledColours = colours.filter((box) => box.checked).map((box) => box.value).join();
    if (chosen !== filledColours) rulesEdited = true;
    updateNotes();
  }
}

field('archidekt').addEventListener('change', fillFromArchidekt);
field('archidekt').addEventListener('input', (event) => {
  if (event.inputType === 'insertFromPaste') fillFromArchidekt();
});

let lossAccepted = false;
let saving = false;

/* Save, then open another view, or the list of decks if there's no view */
function submitEditor(view = '') {
  lossAccepted = true;
  field('view').value = view;
  editor.requestSubmit();
  // In case something needed filling in first
  field('view').value = '';
  lossAccepted = false;
}

editor.addEventListener('input', (event) => {
  if (event.target.name === 'mode' || event.target.closest('#ai')) return;
  unsaved = true;
  if (event.target.closest('.pane')) rulesEdited = true;
});
editor.addEventListener('change', (event) => {
  if (event.target.name === 'mode') switchMode(event.target.value);
});
editor.addEventListener('submit', async (event) => {
  if (lossAccepted || !couldLoseRules()) {
    unsaved = false;
    saving = true;
    return;
  }
  event.preventDefault();
  const lost = await lostBySearch();
  const save = !lost || await showDialog({
    title: 'Save this deck?',
    text: lost,
    confirm: 'Save anyway',
    cancel: 'Keep editing',
  });
  if (save) submitEditor();
});
editor.addEventListener('formdata', (event) => {
  // Also used for requests that need the view as it is, like adding a suggestion
  if (!saving) return;
  saving = false;
  // Only looking at a view shouldn't change how the deck is written
  if (rulesEdited || !savedAs) return;
  if (savedAs === 'search') event.formData.set('mode', 'search');
  else if (mode === 'search') event.formData.set('mode', 'yaml');
});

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
  if (mode !== 'form') {
    const text = field(mode).value.toLowerCase();
    return /^[\w-]+$/.test(value) ? text.split(/[^\w-]+/).includes(value) : text.includes(value);
  }
  return lines(`match-${name}`).includes(value) || lines(`exclude-${name}`).includes(value);
}

async function addRule(name, value, part = 'match') {
  const box = field(mode === 'form' ? `${part}-${name}` : mode);
  if (mode !== 'form') {
    const body = new FormData(editor);
    body.set('rule-field', name);
    body.set('rule-value', value);
    body.set('rule-part', part);
    const response = await fetch(editor.dataset.addRule, { method: 'POST', body });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    box.value = data.text;
  } else if (!lines(`${part}-${name}`).includes(value.toLowerCase())) {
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
    reveal('details');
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
    if (inForm) {
      if (found.length) list.closest('details').open = true;
      for (const [name, rules] of ruleLists) {
        if (name.startsWith(`${part}-`)) rules.flag(found.filter((item) => name === `${part}-${item.field}`).map((item) => item.text));
      }
    }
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

const checkedBoxes = [field('search'), field('yaml')];
editor.addEventListener('input', (event) => {
  const finishesLine = ['insertLineBreak', 'insertFromPaste'].includes(event.inputType);
  if (finishesLine && checkedBoxes.includes(event.target)) checkSpelling();
});
// Fires on leaving a box that was edited
editor.addEventListener('change', (event) => {
  if (checkedBoxes.includes(event.target)) checkSpelling();
});

const ruleLists = new Map([...editor.querySelectorAll('.rule-row')].map((row) => [
  row.querySelector('textarea').name,
  addRuleList(row, () => {
    closeCompletions();
    checkSpelling();
  }),
]));

const completed = {
  otag: editor.dataset.searchOtag,
  art: editor.dataset.searchArt,
  keyword: editor.dataset.searchKeyword,
  type: editor.dataset.searchType,
  name: editor.dataset.searchName,
};
const entries = new Map([...ruleLists].filter(([name]) => name.split('-')[1] in completed).map(([, list]) => [list.entry, list]));
const closeCompletions = addAutocomplete([...checkedBoxes, ...entries.keys()], completed, (box) => {
  if (entries.has(box)) entries.get(box).finish();
  else checkSpelling();
});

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
  preview.scrollIntoView({ block: 'nearest' });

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
  preview.scrollIntoView(); // there's only room to once it has cards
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
