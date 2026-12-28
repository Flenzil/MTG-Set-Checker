/* Edit a deck's theme where it's shown: see theme.html */
document.addEventListener('click', (event) => {
  const button = event.target.closest('.theme-edit');
  if (button) editTheme(button.closest('.theme'));
});

function editTheme(theme) {
  const text = theme.querySelector('.theme-text');
  const editButton = theme.querySelector('.theme-edit');

  const form = document.createElement('form');
  form.className = 'theme-form';
  const box = document.createElement('textarea');
  box.rows = 2;
  box.maxLength = 1000;
  box.value = text.textContent;
  box.placeholder = 'Evil machines and things that hate life';
  box.setAttribute('aria-label', `Theme of ${theme.dataset.name}`);
  const save = document.createElement('button');
  save.textContent = 'Save';
  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.className = 'secondary';
  cancel.textContent = 'Cancel';
  const error = document.createElement('p');
  error.setAttribute('role', 'alert');
  form.append(box, save, cancel, error);

  const close = () => {
    form.remove();
    text.hidden = !text.textContent;
    editButton.hidden = false;
    editButton.textContent = text.textContent ? 'Edit theme' : '+ Add a theme';
    editButton.focus();
  };

  cancel.addEventListener('click', close);
  box.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') close();
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    save.disabled = true;
    try {
      const body = new URLSearchParams({ name: theme.dataset.name, theme: box.value });
      const response = await fetch(document.body.dataset.saveTheme, { method: 'POST', body });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      text.textContent = data.theme;
      close();
    } catch (problem) {
      error.textContent = `The theme wasn't saved. ${problem.message}`;
      save.disabled = false;
    }
  });

  text.hidden = true;
  editButton.hidden = true;
  theme.append(form);
  box.focus();
  box.setSelectionRange(box.value.length, box.value.length);
}
