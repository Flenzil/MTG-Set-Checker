/* Rules suggested by Claude. Only loaded if Claude Code is installed, and uses the functions in editor.js */
{
  const section = document.getElementById('ai');
  const toggle = document.getElementById('ai-on');
  const panel = document.getElementById('ai-panel');
  const askButton = document.getElementById('ask');
  const status = document.getElementById('ai-status');
  const list = document.getElementById('ai-rules');
  const useTheme = document.getElementById('use-theme');
  const BROAD = 1000;
  const FIELD_NAMES = { type: 'Card type', otag: 'Tag', art: 'Art tag', keyword: 'Keyword', oracle: 'Rules text', mv: 'Mana value' };

  toggle.addEventListener('change', async () => {
    const on = toggle.checked;
    panel.hidden = !on;
    askButton.hidden = !on;
    try {
      const response = await fetch(section.dataset.toggle, { method: 'POST', body: new URLSearchParams({ on }) });
      if (!response.ok) throw new Error();
    } catch {
      toggle.checked = !on;
      panel.hidden = on;
      askButton.hidden = on;
      showMessage("The AI suggestions setting couldn't be saved.");
    }
  });

  function showRule({ part, field: name, value, reason, ...about }) {
    const item = document.createElement('li');
    const text = document.createElement('div');
    const rule = document.createElement('strong');
    rule.textContent = `${part === 'exclude' ? 'Never show: ' : ''}${FIELD_NAMES[name]} “${value}”`;
    const why = document.createElement('p');
    why.textContent = reason;
    const count = document.createElement('p');
    count.className = 'rule-count';
    text.append(rule, why, count);

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'secondary';
    button.textContent = 'Add';
    button.setAttribute('aria-label', `Add ${rule.textContent}`);
    if (name === 'otag' || name === 'art') addTooltip(button, aboutTag(about));
    button.addEventListener('click', async () => {
      // One at a time, as each addition builds on the last
      const buttons = [...list.querySelectorAll('button:not([data-added])')];
      for (const other of buttons) other.disabled = true;
      try {
        await addRule(name, value, part);
        button.dataset.added = '';
        button.textContent = 'Added';
        showMessage('');
      } catch (error) {
        showMessage(error.message);
      }
      for (const other of buttons) other.disabled = 'added' in other.dataset;
    });
    item.append(text, button);
    list.append(item);
    return count;
  }

  /* Say how many cards each rule matches, one at a time to stay within Scryfall's rate limit */
  let latestAsk = 0;
  async function countMatches(shown, current) {
    for (const [{ part, field: name, value }, count] of shown) {
      const body = new FormData(editor);
      body.set('rule-field', name);
      body.set('rule-value', value);
      try {
        const response = await fetch(section.dataset.count, { method: 'POST', body });
        if (current !== latestAsk) return;
        if (!response.ok) continue; // only a help, so not worth interrupting for
        const { total } = await response.json();
        count.textContent = `${part === 'exclude' ? 'Hides' : 'Finds'} ${countCards(total)} across all sets`
          + (total > BROAD ? ', which is a lot' : '');
      } catch {
        return;
      }
    }
  }

  useTheme.addEventListener('click', () => {
    reveal('theme');
    field('theme').value = status.textContent;
    field('theme').dispatchEvent(new Event('input', { bubbles: true }));
    useTheme.hidden = true;
    field('theme').focus();
  });

  askButton.addEventListener('click', async () => {
    const current = ++latestAsk;
    askButton.disabled = true;
    useTheme.hidden = true;
    list.hidden = true;
    list.replaceChildren();
    status.textContent = 'Claude is looking at the deck. This usually takes 15 to 40 seconds.';
    try {
      const response = await fetch(section.dataset.ask, { method: 'POST', body: new FormData(editor) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      const rules = data.rules.filter((rule) => !hasRule(rule.field, rule.value.toLowerCase()));
      status.textContent = rules.length ? data.summary : 'Claude has nothing to add to the rules.';
      // Offer what Claude thinks the deck is about, unless the player has said
      useTheme.hidden = !rules.length || Boolean(field('theme').value.trim());
      const shown = rules.map((rule) => [rule, showRule(rule)]);
      list.hidden = !rules.length;
      countMatches(shown, current);
    } catch (error) {
      status.textContent = error.message;
    } finally {
      askButton.disabled = false;
    }
  });
}
