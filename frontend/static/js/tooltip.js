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

function addTooltip(element, lines) {
  const show = () => {
    tooltip.replaceChildren(...lines.map((line) => {
      const paragraph = document.createElement('p');
      paragraph.textContent = line;
      return paragraph;
    }));
    tooltip.hidden = false;

    // Below the element, or above it if there's no room, and never off the side
    const gap = 8;
    const target = element.getBoundingClientRect();
    const { width, height } = tooltip.getBoundingClientRect();
    const fitsBelow = target.bottom + gap + height <= document.documentElement.clientHeight;
    const furthestLeft = document.documentElement.clientWidth - width - gap;
    tooltip.style.top = `${fitsBelow ? target.bottom + gap : target.top - gap - height}px`;
    tooltip.style.left = `${Math.max(gap, Math.min(target.left, furthestLeft))}px`;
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
