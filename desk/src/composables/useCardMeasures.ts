import { onUnmounted, reactive } from "vue";

export type CardMeasure = { full: number; compact: number };

const BORDER = 2;
const ROW_PADDING = 12;

/** Keeps the full height and first-row height of each SidebarCard, by key, as they change. */
export function useCardMeasures() {
  const measures = reactive<Record<string, CardMeasure>>({});
  const observed: Record<string, HTMLElement> = {};
  const resizeObserver = new ResizeObserver((entries) =>
    entries.forEach(({ target }) => measureCard(target as HTMLElement))
  );
  onUnmounted(() => resizeObserver.disconnect());

  function track(key: string, wrapper: unknown) {
    const card = (wrapper as HTMLElement | null)?.querySelector<HTMLElement>(
      "[data-slot=sidebar-card]"
    );
    if (!card || observed[key] === card) return;
    if (observed[key]) resizeObserver.unobserve(observed[key]);
    card.dataset.cardKey = key;
    resizeObserver.observe(card);
    observed[key] = card;
  }

  function measureCard(card: HTMLElement) {
    const row =
      card.querySelector<HTMLElement>("[data-slot=title]")?.parentElement;
    const compact = row
      ? row.offsetTop + row.offsetHeight + ROW_PADDING
      : card.offsetHeight;
    measures[card.dataset.cardKey!] = {
      full: card.offsetHeight + BORDER,
      compact: compact + BORDER,
    };
  }

  return { measures, track };
}
