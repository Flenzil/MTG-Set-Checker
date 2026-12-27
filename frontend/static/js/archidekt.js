const form = document.getElementById('link-decks');
const button = document.getElementById('link-button');
const selects = [...form.querySelectorAll('select')];

function update() {
  const chosen = selects.map((select) => select.value).filter(Boolean);
  for (const select of selects) {
    const repeated = select.value && chosen.filter((name) => name === select.value).length > 1;
    select.setCustomValidity(repeated ? `${select.value} is chosen more than once.` : '');
  }
  button.disabled = chosen.length === 0;
  button.textContent = chosen.length === 1 ? 'Link 1 deck' : `Link ${chosen.length} decks`;
}

form.addEventListener('change', update);
document.getElementById('link-none').addEventListener('click', () => {
  for (const select of selects) select.value = '';
  update();
});
update();
