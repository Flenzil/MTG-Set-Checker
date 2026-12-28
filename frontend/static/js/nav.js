/* Send the Sets link back to the last check made in this tab. See app.js */
{
  const link = document.getElementById('sets-link');
  const saved = JSON.parse(sessionStorage.getItem('sets'));
  if (saved && !link.hasAttribute('aria-current')) link.search = saved.search;
}
