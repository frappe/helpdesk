import type { WindowMode } from "frappe-ui/experimental";
import { nextTick, watch, type Ref } from "vue";

const DURATION_MS = 260;

/**
 * Glides the composer window between docked and floating. The window teleports
 * without remounting, so it is measured before and after the switch and
 * animated from the old box to the new one. Opening straight from the pill,
 * the window has no box yet, so it grows out of the pill instead.
 * `onSettle` runs once the glide lands.
 */
export function useModeTransition(
  windowMode: Readonly<Ref<WindowMode>>,
  getWindow: () => HTMLElement | null,
  getPill: () => HTMLElement | null,
  onSettle: () => void
) {
  watch(windowMode, async (mode, previous) => {
    const win = getWindow();
    if (!win || mode === previous) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    const from = visibleBox(win) ?? visibleBox(getPill());
    if (!from) return;
    await nextTick();
    const to = visibleBox(win);
    if (!to) return;

    const glide = win.animate(
      [
        {
          transformOrigin: "top left",
          transform: `translate(${from.left - to.left}px, ${
            from.top - to.top
          }px) scale(${from.width / to.width}, ${from.height / to.height})`,
        },
        { transformOrigin: "top left", transform: "none" },
      ],
      { duration: DURATION_MS, easing: "cubic-bezier(0.2, 0, 0, 1)" }
    );
    glide.finished.then(onSettle, () => {});
    // the scale stretches text while the box changes shape, so the contents
    // sit out the glide and fade back in as it lands
    for (const child of win.children) {
      child.animate(
        [{ opacity: 0 }, { opacity: 0, offset: 0.5 }, { opacity: 1 }],
        { duration: DURATION_MS, easing: "ease-out" }
      );
    }
  });
}

function visibleBox(element: HTMLElement | null) {
  const box = element?.getBoundingClientRect();
  return box?.width && box.height ? box : null;
}
