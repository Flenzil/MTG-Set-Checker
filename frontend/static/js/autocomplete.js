/* Suggests tags while one is being typed in the deck editor. Used by editor.js */
const TAG_FIELD = '(?:otag|oracletag|function)';

/* The part of a box's text that is the tag being typed, or null if it isn't one */
function findTag(box) {
  const { value, selectionStart: caret, selectionEnd } = box;
  if (caret !== selectionEnd) return null;
  const before = value.slice(0, caret);
  const line = before.slice(before.lastIndexOf('\n') + 1);
  const restOfLine = value.slice(caret).split('\n')[0];

  // In the form, each line is a tag
  if (box.name.endsWith('-otag')) {
    const text = line.trimStart();
    return { text, start: caret - text.length, end: caret + restOfLine.length };
  }

  let match = line.match(new RegExp(`\\b${TAG_FIELD}:"?([\\w-]*)$`));
  if (!match && box.name === 'yaml') {
    // otag: mill, or otag: [mill, recursion]
    match = line.match(new RegExp(`^[\\s-]*${TAG_FIELD}:\\s*(?:\\[(?:[^\\]]*,)?\\s*)?["']?([\\w-]*)$`));
    if (!match && isInTagList(before)) match = line.match(/^\s*-\s+["']?([\w-]*)$/);
  }
  if (!match) return null;
  return { text: match[1], start: caret - match[1].length, end: caret + restOfLine.match(/^[\w-]*/)[0].length };
}

/* Whether the last line is an item in a YAML list of tags */
function isInTagList(text) {
  const lines = text.split('\n');
  const indent = lines.pop().match(/^\s*/)[0].length;
  const heading = lines.findLast((line) => line.trim() && !line.trim().startsWith('#')
    && !(line.match(/^\s*/)[0].length === indent && line.trim().startsWith('- ')));
  return new RegExp(`^[\\s-]*${TAG_FIELD}:\\s*(#.*)?$`).test(heading || '');
}

/* Where a position in a box's text is on screen, found by laying out a copy of it */
function caretPosition(box, index) {
  const copy = document.createElement('div');
  const style = getComputedStyle(box);
  for (const name of ['font', 'lineHeight', 'letterSpacing', 'padding', 'border', 'tabSize']) copy.style[name] = style[name];
  Object.assign(copy.style, {
    position: 'fixed', top: 0, left: 0, visibility: 'hidden', boxSizing: 'border-box',
    width: `${box.clientWidth + parseFloat(style.borderLeftWidth) + parseFloat(style.borderRightWidth)}px`,
    whiteSpace: 'pre-wrap', overflowWrap: 'break-word',
  });
  const marker = document.createElement('span');
  marker.textContent = box.value.slice(index) || '.';
  copy.append(box.value.slice(0, index), marker);
  document.body.append(copy);
  const { left, top } = marker.getClientRects()[0];
  copy.remove();

  const outside = box.getBoundingClientRect();
  const height = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.2;
  // Kept beside the box if that line is scrolled out of view
  const y = Math.max(outside.top, Math.min(outside.top + top - box.scrollTop, outside.bottom - height));
  return { left: outside.left + left, top: y, bottom: y + height };
}

function addAutocomplete(boxes, url, onChoose) {
  const list = document.createElement('ul');
  list.id = 'completions';
  list.setAttribute('role', 'listbox');
  list.setAttribute('aria-label', 'Matching tags');
  list.hidden = true;
  document.body.append(list);

  let box = null;
  let found = [];
  let pointing = false;
  let latest = 0;
  let choosing = false;
  const selected = () => list.querySelector('[aria-selected="true"]');

  function close() {
    latest++; // ignore any results still on their way
    list.hidden = true;
    hideTooltip();
    box?.removeAttribute('aria-activedescendant');
  }

  function place() {
    const tag = findTag(box);
    if (!tag) return close();
    const gap = 6;
    const caret = caretPosition(box, tag.start);
    const { width, height } = list.getBoundingClientRect();
    const { clientWidth, clientHeight } = document.documentElement;
    const fitsBelow = caret.bottom + gap + height <= clientHeight || caret.top - gap - height < 0;
    list.style.top = `${fitsBelow ? caret.bottom + gap : caret.top - gap - height}px`;
    list.style.left = `${Math.max(gap, Math.min(caret.left, clientWidth - width - gap))}px`;
  }

  function describe(item) {
    showTooltip(aboutTag(found[[...list.children].indexOf(item)]));
    placeTooltipBeside(list);
  }

  function select(item) {
    selected()?.setAttribute('aria-selected', 'false');
    item.setAttribute('aria-selected', 'true');
    item.scrollIntoView({ block: 'nearest' });
    box.setAttribute('aria-activedescendant', item.id);
    describe(item);
  }

  function choose(item) {
    const tag = findTag(box);
    close();
    if (!tag) return;
    box.focus();
    box.setSelectionRange(tag.start, tag.end);
    choosing = true;
    // Unlike setting the value, this can be undone with Ctrl+Z
    if (!document.execCommand('insertText', false, item.dataset.name)) {
      box.setRangeText(item.dataset.name, tag.start, tag.end, 'end');
      box.dispatchEvent(new Event('input', { bubbles: true }));
    }
    choosing = false;
    onChoose();
  }

  async function suggest() {
    const current = ++latest;
    const tag = findTag(box);
    if (!tag || tag.text.trim().length < 2) return close();
    let results;
    try {
      const response = await fetch(`${url}?${new URLSearchParams({ q: tag.text })}`);
      if (!response.ok) return;
      results = await response.json();
    } catch {
      return; // only a convenience, so not worth interrupting for
    }
    if (current !== latest) return;
    found = results;
    pointing = false;
    hideTooltip();
    if (!found.length || (found.length === 1 && found[0].name === tag.text)) return close();

    list.replaceChildren(...found.map(({ name, description, cards }, i) => {
      const item = document.createElement('li');
      item.id = `completion-${i}`;
      item.dataset.name = name;
      item.setAttribute('role', 'option');
      item.setAttribute('aria-selected', 'false');
      for (const [part, text] of [['b', name], ['span', cards.toLocaleString()], ['p', description]]) {
        const element = document.createElement(part);
        element.textContent = text;
        item.append(element);
      }
      return item;
    }));
    box.removeAttribute('aria-activedescendant');
    list.hidden = false;
    list.scrollTop = 0;
    place();
  }

  for (const each of boxes) {
    each.setAttribute('aria-autocomplete', 'list');
    each.setAttribute('aria-controls', list.id);
    each.addEventListener('input', () => {
      if (choosing) return;
      box = each;
      suggest();
    });
    each.addEventListener('blur', close);
    each.addEventListener('click', close);
    each.addEventListener('keydown', (event) => {
      if (list.hidden || event.isComposing) return;
      const items = [...list.children];
      const index = items.indexOf(selected());
      if (event.key === 'ArrowDown') select(items[(index + 1) % items.length]);
      else if (event.key === 'ArrowUp') select(items[index <= 0 ? items.length - 1 : index - 1]);
      // Only once one is selected, so that Enter can still start a new line
      else if ((event.key === 'Enter' || event.key === 'Tab') && index >= 0) choose(items[index]);
      else if (event.key === 'Escape') close();
      else {
        if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) close();
        return;
      }
      event.preventDefault();
    });
  }

  // Keeps the focus in the box
  list.addEventListener('mousedown', (event) => event.preventDefault());
  list.addEventListener('click', (event) => {
    const item = event.target.closest('li');
    if (item) choose(item);
  });
  const describePointed = (event) => {
    const item = event.target.closest('li');
    if (item) describe(item);
  };
  // The list can open under a mouse that's just resting there, so wait for it to move
  list.addEventListener('mousemove', (event) => {
    if (pointing || !(event.movementX || event.movementY)) return;
    pointing = true;
    describePointed(event);
  });
  list.addEventListener('mouseover', (event) => { if (pointing) describePointed(event); });
  list.addEventListener('mouseleave', hideTooltip);
  const follow = (event) => { if (!list.hidden && event.target !== list) place(); };
  window.addEventListener('scroll', follow, { capture: true, passive: true });
  window.addEventListener('resize', follow);
}
