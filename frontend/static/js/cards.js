/* Flip double-faced cards, wherever cards.html is used */
document.addEventListener('click', (event) => {
  const button = event.target.closest('.flip');
  if (!button) return;
  for (const img of button.closest('.card').querySelectorAll('img')) img.hidden = !img.hidden;
});
