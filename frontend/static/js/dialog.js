/* Popups in the style of the page. Resolves to true if confirmed.
   Without a cancel label there is only one button */
function showDialog({ title, text = '', confirm = 'OK', cancel }) {
  const dialog = document.createElement('dialog');
  const heading = document.createElement('h2');
  heading.id = 'dialog-title';
  heading.textContent = title;
  dialog.setAttribute('aria-labelledby', heading.id);

  const body = document.createElement('p');
  body.textContent = text;
  body.hidden = !text;

  const buttons = document.createElement('div');
  buttons.className = 'dialog-actions';
  dialog.append(heading, body, buttons);
  document.body.append(dialog);

  return new Promise((resolve) => {
    const finish = (confirmed) => {
      dialog.close(); // gives focus back to where it was
      dialog.remove();
      resolve(confirmed);
    };
    const addButton = (label, confirmed, className) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = label;
      button.className = className;
      button.addEventListener('click', () => finish(confirmed));
      buttons.append(button);
      return button;
    };
    const confirmButton = addButton(confirm, true, '');
    const cancelButton = cancel && addButton(cancel, false, 'secondary');

    // Escape was pressed
    dialog.addEventListener('cancel', (event) => {
      event.preventDefault();
      finish(false);
    });
    dialog.showModal();
    (cancelButton || confirmButton).focus();
  });
}

/* Problems with a form, in place of the browser's own bubbles */
document.addEventListener('invalid', async (event) => {
  event.preventDefault();
  if (document.querySelector('dialog')) return; // one at a time
  const box = event.target;
  await showDialog({ title: box.dataset.invalid || box.validationMessage });
  box.focus();
}, true);
