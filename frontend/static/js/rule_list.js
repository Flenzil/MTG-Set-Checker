/* Shows the lines of a box as a list of rules that can each be edited or removed, with somewhere to add more.
   The box itself is hidden, but still holds the rules, so changes to it need an input event to be shown. */
function addRuleList(row, onChange) {
  const box = row.querySelector('textarea');
  const list = row.querySelector('.rules');
  const entry = row.querySelector('input');
  const label = entry.getAttribute('aria-label');
  const example = entry.dataset.example;
  let editing = null; // the rule that's being changed, if it isn't a new one
  let flagged = [];
  const rules = () => box.value.split('\n').map((line) => line.trim()).filter(Boolean);
  const isSame = (a, b) => a.toLowerCase() === b.toLowerCase();

  function save(next) {
    box.value = next.join('\n');
    box.dispatchEvent(new Event('input', { bubbles: true }));
    onChange();
  }

  function remove(rule, event) {
    save(rules().filter((each) => each !== rule));
    if (event.detail === 0) entry.focus(); // from the keyboard, which would lose its place
  }

  function edit(rule) {
    editing = rule;
    entry.value = rule;
    show();
    entry.focus();
    entry.select();
  }

  function stopEditing() {
    editing = null;
    entry.value = '';
    show();
  }

  /* Turn what's been typed into rules */
  function finish(lines = [entry.value]) {
    const before = rules();
    const added = lines.map((line) => line.trim()).filter(Boolean);
    const at = editing === null ? -1 : before.indexOf(editing);
    const next = at < 0 ? [...before, ...added] : before.toSpliced(at, 1, ...added);
    const unique = next.filter((rule, i) => next.findIndex((each) => isSame(each, rule)) === i);
    stopEditing();
    if (unique.join('\n') !== before.join('\n')) save(unique);
  }

  function makeItem(rule) {
    const item = document.createElement('li');
    item.dataset.rule = rule;
    const text = document.createElement('button');
    text.type = 'button';
    text.textContent = rule;
    text.title = 'Edit';
    text.addEventListener('click', () => edit(rule));
    const cross = document.createElement('button');
    cross.type = 'button';
    cross.textContent = '×';
    cross.setAttribute('aria-label', `Remove ${rule}`);
    cross.addEventListener('click', (event) => remove(rule, event));
    item.append(text, cross);
    return item;
  }

  /* Only touches what's different, as replacing a button while it's being pressed would lose the click */
  function show() {
    const wanted = rules();
    const items = new Map();
    for (const item of [...list.querySelectorAll('li[data-rule]')]) {
      if (wanted.includes(item.dataset.rule)) items.set(item.dataset.rule, item);
      else item.remove();
    }
    let next = list.firstElementChild;
    for (const rule of new Set(wanted)) {
      const item = items.get(rule) ?? makeItem(rule);
      if (item === next) next = next.nextElementSibling;
      else list.insertBefore(item, next);
      item.hidden = rule === editing;
      item.classList.toggle('misspelled', flagged.some((each) => isSame(each, rule)));
    }
  }

  box.addEventListener('input', show);
  // Clicking anywhere in the row is enough
  list.addEventListener('click', (event) => { if (event.target === list) entry.focus(); });
  entry.addEventListener('focus', () => { entry.placeholder = example; });
  entry.addEventListener('blur', () => {
    if (document.activeElement === entry) return; // only went to another window
    entry.placeholder = '+ Add';
    finish();
  });
  entry.addEventListener('paste', (event) => {
    const lines = event.clipboardData.getData('text').split(/\r?\n/);
    if (lines.filter((line) => line.trim()).length < 2) return;
    event.preventDefault();
    finish(lines);
  });
  // On the row, so that choosing something from auto-complete comes first
  row.addEventListener('keydown', (event) => {
    if (event.target !== entry || event.defaultPrevented || event.isComposing) return;
    if (event.key === 'Enter') {
      event.preventDefault();
      finish();
    } else if (event.key === 'Escape') stopEditing();
  });

  entry.setAttribute('aria-label', `Add to ${label}`);
  show();
  return {
    entry,
    finish,
    flag(texts) {
      flagged = texts;
      show();
    },
  };
}
