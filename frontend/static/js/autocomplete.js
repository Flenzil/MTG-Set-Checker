/* Suggests tags, keywords, types and card names while one is being typed in the deck editor. Used by editor.js */
const TERM_NAMES = { otag: '(?:otag|oracletag|function)', art: '(?:art|atag|arttag)', keyword: '(?:keyword|kw)', type: '(?:type|t)', name: 'name' };
// There are so many card names that two letters would match thousands
const MIN_LENGTH = { name: 3 };

/* The tag, keyword, type or name that a position in a box's text is in, or null if it isn't in one.
   write gives the text to put between start and end to change it. */
function findTerm(box, index) {
  const before = box.value.slice(0, index);
  const line = before.slice(before.lastIndexOf('\n') + 1);
  const restOfLine = box.value.slice(index).split('\n')[0];
  const term = (field, text, rest, write) => (
    { field, text, start: index - text.length, end: index + restOfLine.match(rest)[0].trimEnd().length, write });
  const endQuote = (quote, end) => (box.value[end] === quote ? '' : quote);

  for (const [field, names] of Object.entries(TERM_NAMES)) {
    // In the form, each line is one
    if (box.name.endsWith(`-${field}`)) return term(field, line.replace(/^\s*"?/, ''), /^[^"]*/, (name) => name);

    // In a search, one with spaces needs quotes
    const search = line.match(new RegExp(`\\b${names}:(?:(")([^"]*)|([\\w\\p{L}'!-]*))$`, 'u'));
    if (search) {
      const found = search[1]
        ? term(field, search[2], /^[^":()]*(?=")|^[\w\p{L}'!-]*/u, (name) => name + endQuote('"', found.end))
        : term(field, search[3], /^[\w\p{L}'!-]*/u, (name) => (/[^\w-]/.test(name) ? `"${name}"` : name));
      return found;
    }
    if (box.name !== 'yaml') continue;

    // otag: mill, or otag: [mill, recursion]
    const value = `(?:"([^"]*)|'((?:[^']|'')*)|((?:[^\\s"'\\[\\],:#][^"\\[\\],:#]*)?))$`;
    const earlier = `(?:\\[(?:(?:"[^"]*"|'[^']*'|[^"'\\]])*,)?\\s*)?`;
    const yaml = line.match(new RegExp(`^[\\s-]*${names}:\\s*${earlier}${value}`))
      || (isInList(before, names) && line.match(new RegExp(`^\\s*-\\s+${value}`)));
    if (yaml) {
      const [, double, single, plain] = yaml;
      if (plain !== undefined) return term(field, plain, /^[^"[\],:#]*/, quoteYaml);
      const quote = double === undefined ? "'" : '"';
      const rest = quote === '"' ? /^[^"]*(?=")|^[\w-]*/ : /^[^']*(?=')|^[\w-]*/;
      const found = term(field, double ?? single, rest, (name) => (
        (quote === "'" ? name.replaceAll("'", "''") : name) + endQuote(quote, found.end)));
      return found;
    }
  }
  return null;
}

/* Some characters, like the comma in a card's name, mean something else in YAML without quotes */
const quoteYaml = (name) => (/^[^\p{L}\p{N}]|[,:#[\]{}]/u.test(name) ? `'${name.replaceAll("'", "''")}'` : name);

/* Every place that a box has a tag or keyword */
function findTerms(box, field, text) {
  const value = box.value.toLowerCase();
  const wanted = text.toLowerCase();
  const found = [];
  for (let at = value.indexOf(wanted); at >= 0; at = value.indexOf(wanted, at + 1)) {
    const term = findTerm(box, at + wanted.length);
    if (term?.field === field && value.slice(term.start, term.end).trim() === wanted) found.push(term);
  }
  return found;
}

/* Whether the last line is an item in a YAML list of terms with one of these names */
function isInList(text, names) {
  const lines = text.split('\n');
  const indent = lines.pop().match(/^\s*/)[0].length;
  const heading = lines.findLast((line) => line.trim() && !line.trim().startsWith('#')
    && !(line.match(/^\s*/)[0].length === indent && line.trim().startsWith('- ')));
  return new RegExp(`^[\\s-]*${names}:\\s*(#.*)?$`).test(heading || '');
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

/* urls has where to search for each field */
function addAutocomplete(boxes, urls, onChoose) {
  const list = document.createElement('ul');
  list.id = 'completions';
  list.setAttribute('role', 'listbox');
  list.setAttribute('aria-label', 'Matches');
  list.hidden = true;
  document.body.append(list);

  let box = null;
  let found = [];
  let pointing = false;
  let latest = 0;
  let choosing = false;
  const typed = () => (box.selectionStart === box.selectionEnd ? findTerm(box, box.selectionStart) : null);
  const selected = () => list.querySelector('[aria-selected="true"]');

  function close() {
    latest++; // ignore any results still on their way
    list.hidden = true;
    hideTooltip();
    box?.removeAttribute('aria-activedescendant');
  }

  function place() {
    const term = typed();
    if (!term) return close();
    const gap = 6;
    const caret = caretPosition(box, term.start);
    const { width, height } = list.getBoundingClientRect();
    const { clientWidth, clientHeight } = document.documentElement;
    const fitsBelow = caret.bottom + gap + height <= clientHeight || caret.top - gap - height < 0;
    list.style.top = `${fitsBelow ? caret.bottom + gap : caret.top - gap - height}px`;
    list.style.left = `${Math.max(gap, Math.min(caret.left, clientWidth - width - gap))}px`;
  }

  function describe(item) {
    const about = aboutTag(found[[...list.children].indexOf(item)]);
    if (!about.length) return hideTooltip();
    showTooltip(about);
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
    const term = typed();
    close();
    if (!term) return;
    box.focus();
    const text = term.write(item.dataset.name);
    box.setSelectionRange(term.start, term.end);
    choosing = true;
    // Unlike setting the value, this can be undone with Ctrl+Z
    if (!document.execCommand('insertText', false, text)) {
      box.setRangeText(text, term.start, term.end, 'end');
      box.dispatchEvent(new Event('input', { bubbles: true }));
    }
    choosing = false;
    onChoose(box);
  }

  async function suggest() {
    const current = ++latest;
    const term = typed();
    if (!term || term.text.trim().length < (MIN_LENGTH[term.field] ?? 2)) return close();
    let results;
    try {
      const response = await fetch(`${urls[term.field]}?${new URLSearchParams({ q: term.text })}`);
      if (!response.ok) return;
      results = await response.json();
    } catch {
      return; // only a convenience, so not worth interrupting for
    }
    if (current !== latest) return;
    found = results;
    pointing = false;
    hideTooltip();
    if (!found.length || (found.length === 1 && found[0].name === term.text)) return close();

    list.replaceChildren(...found.map(({ name, description, cards, artworks, kind }, i) => {
      const item = document.createElement('li');
      item.id = `completion-${i}`;
      item.dataset.name = name;
      item.setAttribute('role', 'option');
      item.setAttribute('aria-selected', 'false');
      for (const [part, text] of [['b', name], ['span', kind ?? (cards ?? artworks)?.toLocaleString()], ['p', description]]) {
        if (!text) continue;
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
    each.addEventListener('input', (event) => {
      // Only for typing, not text that the page adds
      if (choosing || !event.isTrusted) return;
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
  return close;
}
