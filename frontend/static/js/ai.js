/* Rules suggested by Claude. Only loaded if Claude Code is installed, and uses the functions in editor.js */
{
  const section = document.getElementById('ai');
  const toggle = document.getElementById('ai-on');
  const panel = document.getElementById('ai-panel');
  const askButton = document.getElementById('ask');
  const status = document.getElementById('ai-status');
  const list = document.getElementById('ai-rules');
  const FIELD_NAMES = { type: 'Card type', otag: 'Tag', keyword: 'Keyword', oracle: 'Rules text', mv: 'Mana value' };

  toggle.addEventListener('change', async () => {
    const on = toggle.checked;
    panel.hidden = !on;
    try {
      const response = await fetch(section.dataset.toggle, { method: 'POST', body: new URLSearchParams({ on }) });
      if (!response.ok) throw new Error();
    } catch {
      toggle.checked = !on;
      panel.hidden = on;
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
    text.append(rule, why);

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'secondary';
    button.textContent = 'Add';
    button.setAttribute('aria-label', `Add ${rule.textContent}`);
    if (name === 'otag') addTooltip(button, aboutTag(about));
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
  }

  askButton.addEventListener('click', async () => {
    askButton.disabled = true;
    list.hidden = true;
    list.replaceChildren();
    status.textContent = 'Claude is looking at the deck. This usually takes 10 to 20 seconds.';
    try {
      const response = await fetch(section.dataset.ask, { method: 'POST', body: new FormData(editor) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      const rules = data.rules.filter((rule) => !hasRule(rule.field, rule.value.toLowerCase()));
      status.textContent = rules.length ? data.summary : `${data.summary} Claude has nothing to add to its rules.`;
      for (const rule of rules) showRule(rule);
      list.hidden = !rules.length;
    } catch (error) {
      status.textContent = error.message;
    } finally {
      askButton.disabled = false;
    }
  });
}
