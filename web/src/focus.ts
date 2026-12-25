const controls =
  "button:enabled, a[href], input:enabled, select:enabled, summary, [tabindex]";
const shown = (e: Element) => e.getClientRects().length > 0;

/**
 * When the control a person just used goes away, browsers forget the place and Tab
 * starts again at the top of the page. Move to the nearest control still there.
 */
export function keepFocus(root: HTMLElement) {
  let place: Element[] = [];
  document.addEventListener("pointerdown", () => (place = []), true);
  document.addEventListener("focusin", (e) => {
    place = [];
    for (let at = e.target as Element | null; at && at !== root;)
      (place.push(at), (at = at.parentElement));
  });
  new MutationObserver(() => {
    if (!place.length || place[0].isConnected) return;
    const near = place.filter((e) => e.isConnected);
    place = [];
    // Something else already took the focus on purpose.
    if (document.activeElement !== document.body) return;
    for (const area of near) {
      const next =
        area.querySelector<HTMLElement>('.views [aria-pressed="true"]') ??
        [...area.querySelectorAll<HTMLElement>(controls)].find(shown) ??
        (area.matches(controls) ? (area as HTMLElement) : null);
      if (next) return next.focus({ preventScroll: true });
    }
  }).observe(root, { childList: true, subtree: true });
}
