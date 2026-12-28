/* A floating note about an element, shown while it's hovered or focused.
   Each line is a paragraph */
const tooltip = document.createElement('div');
tooltip.id = 'tooltip';
tooltip.setAttribute('role', 'tooltip');
tooltip.hidden = true;
document.body.append(tooltip);

function hideTooltip() {
  tooltip.hidden = true;
}

function showTooltip(lines) {
  tooltip.replaceChildren(...lines.map((line) => {
    const paragraph = document.createElement('p');
    paragraph.textContent = line;
    return paragraph;
  }));
  tooltip.hidden = false;
}

function moveTooltip(left, top) {
  tooltip.style.left = `${left}px`;
  tooltip.style.top = `${top}px`;
}

const TOOLTIP_GAP = 8;

/* Below an element, or above it if there's no room, and never off the side */
function placeTooltipUnder(element) {
  const target = element.getBoundingClientRect();
  const { width, height } = tooltip.getBoundingClientRect();
  const { clientWidth, clientHeight } = document.documentElement;
  const below = target.bottom + TOOLTIP_GAP;
  moveTooltip(
    Math.max(TOOLTIP_GAP, Math.min(target.left, clientWidth - width - TOOLTIP_GAP)),
    below + height <= clientHeight ? below : target.top - TOOLTIP_GAP - height,
  );
}

/* To the right of an element, or to its left, or under it if neither has room */
function placeTooltipBeside(element) {
  const target = element.getBoundingClientRect();
  const { width, height } = tooltip.getBoundingClientRect();
  const { clientWidth, clientHeight } = document.documentElement;
  const right = target.right + TOOLTIP_GAP;
  const left = target.left - TOOLTIP_GAP - width;
  if (right + width > clientWidth && left < 0) return placeTooltipUnder(element);
  moveTooltip(right + width <= clientWidth ? right : left, Math.max(0, Math.min(target.top, clientHeight - height)));
}

const countCards = (count) => `${count.toLocaleString()} ${count === 1 ? 'card' : 'cards'}`;

/* What to say about a tag or keyword, or nothing for things that are never described. Only tags have a count */
function aboutTag({ description, cards, artworks }) {
  if (artworks) { // most of these say all there is to say with their name
    return [description, `Seen in ${artworks.toLocaleString()} ${artworks === 1 ? 'artwork' : 'artworks'}.`].filter(Boolean);
  }
  if (description === undefined) return [];
  return [description || 'This has no description yet.', ...(cards ? [`${countCards(cards)} in Magic.`] : [])];
}

function addTooltip(element, lines) {
  const show = () => {
    showTooltip(lines);
    placeTooltipUnder(element);
  };
  element.setAttribute('aria-describedby', tooltip.id);
  element.addEventListener('mouseenter', show);
  // Scrolling hides it, so bring it back once the mouse moves again
  element.addEventListener('mousemove', () => { if (tooltip.hidden) show(); });
  element.addEventListener('focus', show);
  element.addEventListener('mouseleave', hideTooltip);
  element.addEventListener('blur', hideTooltip);
  element.addEventListener('click', hideTooltip);
}

window.addEventListener('scroll', hideTooltip, { passive: true });
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') hideTooltip();
});
