import { onUnmounted, reactive } from "vue";

export type CardMeasure = { full: number; compact: number; color: string };

const BORDER = 2;
const ROW_PADDING = 12;

/** Keeps the full height, first-row height and colour of each SidebarCard, by key, as they change. */
export function useCardMeasures() {
  const measures = reactive<Record<string, CardMeasure>>({});
  const observed: Record<string, HTMLElement> = {};
  const remeasure = (records: { target: Node }[]) =>
    records.forEach(({ target }) => measureCard(target as HTMLElement));
  const resizeObserver = new ResizeObserver(remeasure);
  const colorObserver = new MutationObserver(remeasure);
  onUnmounted(() => {
    resizeObserver.disconnect();
    colorObserver.disconnect();
  });

  function track(key: string, wrapper: unknown) {
    const card = (wrapper as HTMLElement | null)?.querySelector<HTMLElement>(
      "[data-slot=sidebar-card]"
    );
    if (!card || observed[key] === card) return;
    if (observed[key]) resizeObserver.unobserve(observed[key]);
    card.dataset.cardKey = key;
    resizeObserver.observe(card);
    colorObserver.observe(card, { attributeFilter: ["data-color"] });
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
      color: card.dataset.color ?? "gray",
    };
  }

  return { measures, track };
}
