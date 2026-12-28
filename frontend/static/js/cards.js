/* Flip double-faced cards, wherever cards.html is used */
document.addEventListener('click', (event) => {
  const button = event.target.closest('.flip');
  if (!button) return;
  for (const img of button.closest('.card').querySelectorAll('img')) img.hidden = !img.hidden;
});

/* Show warnings about a query. Misspelled tags get a button that calls fix with the tag */
function showWarnings(list, warnings, misspelled, fix) {
  const items = [
    ...warnings.map((message) => ({ message })),
    ...misspelled,
  ];
  list.replaceChildren(...items.map(({ message, tag, suggestion }) => {
    const item = document.createElement('li');
    const text = document.createElement('span');
    text.textContent = message;
    item.append(text);
    if (suggestion) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = 'Fix spelling';
      button.addEventListener('click', () => fix({ tag, suggestion }, button));
      item.append(button);
    }
    return item;
  }));
  list.hidden = items.length === 0;
}

/* Correct a tag in the deck file, then reload to show the result */
async function fixSavedTag(name, tag, button) {
  button.disabled = true;
  try {
    const response = await fetch(document.body.dataset.fixTag, { method: 'POST', body: new URLSearchParams({ name, tag }) });
    if (!response.ok) throw new Error((await response.json()).error);
    location.reload();
  } catch (error) {
    button.replaceWith(error.message);
  }
}

document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-fix]');
  if (button) fixSavedTag(button.dataset.deck, button.dataset.fix, button);
});
