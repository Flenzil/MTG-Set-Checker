/* Dark mode, remembered between visits. Loaded before the page is drawn, so it
   doesn't flash white first */
{
  const isDark = () => localStorage.getItem('theme') === 'dark';

  const showTheme = () => {
    document.documentElement.classList.toggle('dark', isDark());
    const button = document.getElementById('theme');
    if (button) button.textContent = isDark() ? 'Light mode' : 'Dark mode';
  };

  showTheme();
  document.addEventListener('DOMContentLoaded', () => {
    showTheme();
    document.getElementById('theme').addEventListener('click', () => {
      localStorage.setItem('theme', isDark() ? 'light' : 'dark');
      showTheme();
    });
  });
  // Changed in another tab, or before coming back to this page
  window.addEventListener('storage', showTheme);
  window.addEventListener('pageshow', showTheme);
}
