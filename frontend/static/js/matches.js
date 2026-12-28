/* Every card that suits one deck, loaded a page at a time while scrolling */
{
  const section = document.getElementById('matches');
  const { name, order, url } = section.dataset;
  const status = document.getElementById('status');
  const moreStatus = document.getElementById('more-status');
  const end = document.getElementById('load-more');
  const retry = document.getElementById('retry');
  const places = section.dataset.archidekt ? fetchPlaces(section) : Promise.resolve({});

  /* Selected cards by name, as they may not have loaded yet and each order can show a different printing */
  const storageKey = `matches:${name}`;
  const selected = new Map(JSON.parse(sessionStorage.getItem(storageKey)) ?? []);
  const keyOf = (input) => input.closest('.card').dataset.key;

  function updateSelection() {
    for (const input of section.querySelectorAll('.pick input')) input.checked = selected.has(keyOf(input));
    showCardList(section, [...selected.values()]);
    sessionStorage.setItem(storageKey, JSON.stringify([...selected]));
  }

  section.addEventListener('change', (event) => {
    if (!event.target.matches('.pick input')) return;
    if (event.target.checked) selected.set(keyOf(event.target), event.target.value);
    else selected.delete(keyOf(event.target));
    updateSelection();
  });
  section.querySelector('.clear-cards').addEventListener('click', () => {
    selected.clear();
    updateSelection();
  });

  /* Load the next page whenever the end of the cards is nearly in view */
  let page = 1;
  const observer = new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting) loadPage();
  }, { rootMargin: '1200px' });

  async function loadPage() {
    observer.unobserve(end);
    retry.hidden = true;
    const progress = page === 1 ? status : moreStatus;
    progress.textContent = page === 1 ? 'Searching all sets' : 'Loading more cards';
    try {
      let data;
      // The best fit isn't known until every card has been found
      while (data?.html === undefined) {
        data = await fetchCards(`${url}?${new URLSearchParams({ name, order, page })}`, progress);
        if (data.searched) progress.textContent = `Comparing ${data.searched.toLocaleString()} of ${plural(data.total, 'card')}`;
      }
      const { html, total, more, warnings, misspelled } = data;
      section.querySelector('.cards').insertAdjacentHTML('beforeend', html);
      if (page === 1) {
        status.textContent = `${plural(total, 'matching card')} from all sets`;
        showWarnings(section.querySelector('.warnings'), warnings, misspelled,
          (item, button) => fixSavedSpelling(name, item, button));
      }
      moreStatus.textContent = '';
      updateSelection();
      places.then((found) => markOwnedCards(section, found));
      page++;
      if (more) observer.observe(end); // checks again straight away, in case there's still room
    } catch (error) {
      progress.textContent = `The cards didn't load. ${error.message}`;
      retry.hidden = false;
    }
  }

  retry.addEventListener('click', loadPage);
  loadPage();
}
