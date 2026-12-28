/* Flip double-faced cards, wherever cards.html is used */
document.addEventListener('click', (event) => {
  const button = event.target.closest('.flip');
  if (button) flipCard(button.closest('.card'));
});

/* Images only load once they're shown, so get the other side ready when it's likely to be wanted */
for (const type of ['mouseover', 'focusin']) {
  document.addEventListener(type, (event) => {
    if (event.target.closest?.('.flip')) hiddenSide(event.target.closest('.card')).loading = 'eager';
  });
}

const hiddenSide = (card) => card.querySelector('img[hidden]');

/* Turn a card until it's edge-on, swap the sides, then turn it the rest of the way */
async function flipCard(card) {
  if (card.dataset.flipping) return;
  card.dataset.flipping = 'true';

  const back = hiddenSide(card);
  back.loading = 'eager';
  await Promise.race([back.decode().catch(() => {}), new Promise((resolve) => setTimeout(resolve, 1000))]);

  const link = card.querySelector('a');
  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const turn = (from, to, easing) => link.animate(
    [from, to].map((angle) => ({ transform: `perspective(1000px) rotateY(${angle}deg)` })),
    { duration: still ? 0 : 180, easing, fill: 'forwards' },
  );

  const away = turn(0, 90, 'ease-in');
  await away.finished;
  for (const img of card.querySelectorAll('img')) img.hidden = !img.hidden;
  const round = turn(-90, 0, 'ease-out');
  away.cancel();
  await round.finished;
  round.cancel();
  delete card.dataset.flipping;
}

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
