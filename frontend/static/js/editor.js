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
  document.getElementById('suggestions').hidden = next === 'search';
  document.getElementById('suggest-yaml').hidden = next !== 'yaml';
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
