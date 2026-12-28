/* Flip double-faced cards, wherever cards.html is used */
document.addEventListener('click', (event) => {
  const button = event.target.closest('.flip');
  if (!button) return;
  for (const img of button.closest('.card').querySelectorAll('img')) img.hidden = !img.hidden;
});

/* Show warnings about a query. Misspellings with a correction get a button that calls fix with the item */
function showWarnings(list, warnings, misspelled, fix) {
  const items = [
    ...warnings.map((message) => ({ message })),
    ...misspelled,
  ];
  list.replaceChildren(...items.map((entry) => {
    const item = document.createElement('li');
    const text = document.createElement('span');
    text.textContent = entry.message;
    item.append(text);
    if (entry.suggestion) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = 'Fix spelling';
      button.addEventListener('click', () => fix(entry, button));
      item.append(button);
    }
    return item;
  }));
  list.hidden = items.length === 0;
}

/* Correct a tag or keyword in the deck file, then reload to show the result */
async function fixSavedSpelling(name, { field, text }, button) {
  button.disabled = true;
  try {
    const response = await fetch(document.body.dataset.fixSpelling, { method: 'POST', body: new URLSearchParams({ name, field, text }) });
    if (!response.ok) throw new Error((await response.json()).error);
    location.reload();
  } catch (error) {
    button.replaceWith(error.message);
  }
}

document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-fix]');
  if (button) fixSavedSpelling(button.dataset.deck, { field: button.dataset.field, text: button.dataset.fix }, button);
});
