/* Flip double-faced cards, wherever cards.html is used */
document.addEventListener('click', (event) => {
  const button = event.target.closest('.flip');
  if (!button) return;
  for (const img of button.closest('.card').querySelectorAll('img')) img.hidden = !img.hidden;
});

/* Show warnings about a query above its cards */
function showWarnings(section, warnings) {
  const list = section.querySelector('.warnings');
  list.replaceChildren(...warnings.map((warning) => {
    const item = document.createElement('li');
    item.textContent = warning;
    return item;
  }));
  list.hidden = warnings.length === 0;
}
