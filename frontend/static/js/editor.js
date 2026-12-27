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
}

function fillViews(values) {
  for (const box of editor.querySelectorAll('[name="colour"]')) box.checked = values.colours.includes(box.value);
  for (const part of ['match', 'exclude']) {
    for (const [name, text] of Object.entries(values[part])) field(`${part}-${name}`).value = text;
  }
  field('search').value = values.search;
  field('yaml').value = values.yaml;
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
      showMessage(error.message);
      return;
    }
  }
  if (next === 'form' && field('simple').value === 'false') {
    showMessage("This deck has rules the form can't show. Edit it as a search or YAML instead.");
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

window.addEventListener('beforeunload', (event) => {
  if (unsaved) event.preventDefault();
});

/* Preview */
const preview = document.getElementById('preview-results');
const previewStatus = document.getElementById('preview-status');
let latestPreview = 0;

document.getElementById('preview').addEventListener('click', async () => {
  const current = ++latestPreview;
  showMessage('');
  showWarnings(preview, []);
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
  showWarnings(preview, data.warnings);
  preview.querySelector('.cards').innerHTML = data.html;
});

document.getElementById('delete')?.addEventListener('submit', (event) => {
  if (confirm('Delete this deck from the deck file?')) unsaved = false;
  else event.preventDefault();
});

showMode(mode);
