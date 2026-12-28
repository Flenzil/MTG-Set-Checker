/* For pages that load cards which can be selected: see card_list.html */
const plural = (n, word) => `${n.toLocaleString()} ${word}${n === 1 ? '' : 's'}`;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/* Get cards from our server. If Scryfall wants a break, count down in the status and then carry on */
async function fetchCards(url, status) {
  while (true) {
    const response = await fetch(url);
    const data = await response.json();
    if (response.status !== 429) {
      if (!response.ok) throw new Error(data.error);
      return data;
    }
    for (let left = data.retry_after; left > 0; left--) {
      status.textContent = `Scryfall asked us to slow down. Resuming in ${left}s`;
      await sleep(1000);
    }
  }
}

/* Where each card is in the Archidekt deck that a section is linked to */
async function fetchPlaces(section) {
  try {
    const response = await fetch(section.dataset.archidekt);
    const places = await response.json();
    if (!response.ok) throw new Error(places.error);
    return places;
  } catch (error) {
    const message = section.querySelector('.archidekt-error');
    message.textContent = `Cards already in this deck aren't marked. ${error.message}`;
    message.hidden = false;
    return {};
  }
}

/* Explain why a card is here, beside it. The short wait keeps it out of the way of a passing mouse */
{
  const WAIT = 300;
  let timer;
  let current = null;

  function explain(link) {
    if (link === current) return;
    clearTimeout(timer);
    if (current) {
      current.removeAttribute('aria-describedby');
      hideTooltip();
    }
    current = link;
    const fits = JSON.parse(link?.closest('.card').dataset.fits ?? '[]');
    if (!fits.length) return;
    timer = setTimeout(() => {
      showTooltip([`Matches ${plural(fits.length, 'rule')}`, ...fits]);
      placeTooltipBeside(link);
      link.setAttribute('aria-describedby', tooltip.id);
    }, WAIT);
  }

  const cardLink = (event) => event.target.closest?.('.card > a') ?? null;
  document.addEventListener('mouseover', (event) => explain(cardLink(event)));
  document.addEventListener('focusin', (event) => explain(cardLink(event)));
  document.addEventListener('focusout', () => explain(null));
  document.documentElement.addEventListener('mouseleave', () => explain(null));
  window.addEventListener('scroll', () => explain(null), { passive: true });
}

/* Label cards that are already in the linked Archidekt deck */
function markOwnedCards(section, places) {
  for (const card of section.querySelectorAll('.card:not(.is-owned)')) {
    if (!Object.hasOwn(places, card.dataset.key)) continue;
    const label = document.createElement('p');
    label.className = 'owned';
    label.textContent = `In ${places[card.dataset.key] ?? 'deck'}`;
    card.classList.add('is-owned');
    card.querySelector('.card-actions').append(label);
  }
}

/* Selected cards become a list that can be pasted into Archidekt's deck editor */
const selectedCards = (section) => [...section.querySelectorAll('.pick input:checked')];

function showCardList(section, values) {
  section.querySelector('.card-list').hidden = values.length === 0;
  section.querySelector('.card-list textarea').value = values.join('\n');
  section.querySelector('.copy').textContent = `Copy ${plural(values.length, 'card')}`;
}

async function copyCardList(section) {
  const list = section.querySelector('.card-list textarea');
  const button = section.querySelector('.copy');
  try {
    await navigator.clipboard.writeText(list.value);
    button.textContent = 'Copied';
  } catch {
    // Clipboard access needs localhost or HTTPS, so leave the text ready to copy by hand
    list.focus();
    list.select();
    button.textContent = 'Press Ctrl+C';
  }
}

document.addEventListener('click', (event) => {
  const button = event.target.closest('.copy');
  if (button) copyCardList(button.closest('.deck'));
});

/* A deck's name sticks below the header while its cards are scrolled past */
{
  const header = document.querySelector('.site-header');
  const names = [...document.querySelectorAll('.deck > summary, .deck > .page-title')];

  function markStuck() {
    const top = header.getBoundingClientRect().bottom;
    for (const name of names) {
      const deck = name.parentElement;
      const start = deck.getBoundingClientRect().top + parseFloat(getComputedStyle(deck).paddingTop);
      name.classList.toggle('is-stuck', deck.open !== false && start < top - 1);
    }
  }

  window.addEventListener('scroll', markStuck, { passive: true });
  // The header can wrap, and decks appear and grow as they load
  const observer = new ResizeObserver(() => {
    document.documentElement.style.setProperty('--header-height', `${header.getBoundingClientRect().height}px`);
    markStuck();
  });
  for (const element of [header, ...names.map((name) => name.parentElement)]) observer.observe(element);

  for (const deck of document.querySelectorAll('details.deck')) {
    deck.addEventListener('toggle', () => {
      // Closing a deck from part way down would otherwise leave the page somewhere past it
      if (!deck.open && deck.getBoundingClientRect().top < header.offsetHeight) deck.scrollIntoView();
    });
  }
}

/* Offer a way back up once the top of the results is out of view */
{
  const corner = document.getElementById('corner');
  const heading = document.querySelector('.summary, .matches-bar');
  const header = document.querySelector('.site-header');
  const lists = [...document.querySelectorAll('.card-list')];

  function placeCorner() {
    corner.hidden = heading.getBoundingClientRect().bottom > header.offsetHeight;
    if (corner.hidden) return;
    // Sit above a list of selected cards that's in the way
    const height = document.documentElement.clientHeight;
    const space = corner.offsetHeight + 2 * parseFloat(getComputedStyle(corner).right);
    const inTheWay = lists.map((list) => list.getBoundingClientRect())
      .find((box) => box.height && box.top < height && box.bottom > height - space);
    corner.style.setProperty('--raise', `${inTheWay ? height - inTheWay.top : 0}px`);
  }

  if (corner) {
    window.addEventListener('scroll', placeCorner, { passive: true });
    // The page changes height as cards load and decks are closed, and a list as cards are selected
    const observer = new ResizeObserver(placeCorner);
    for (const element of [document.documentElement, document.body, ...lists]) observer.observe(element);

    document.getElementById('to-top').addEventListener('click', () => {
      const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      window.scrollTo({ top: 0, behavior: still ? 'instant' : 'smooth' });
      header.querySelector('a').focus({ preventScroll: true }); // so that Tab carries on from the top
    });
  }
}
