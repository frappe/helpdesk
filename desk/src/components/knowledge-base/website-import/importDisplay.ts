import { RUNNING } from "@helpdesk/shared/settings/WebsiteImport/websiteImport";
import { useTimeoutFn } from "@vueuse/core";
import { computed, type Ref, ref, watch } from "vue";
import type { WebsiteImport } from "./websiteImportState";

export const PHASE = { find: 0, read: 1, draft: 2, closed: 3 };
// An import can outrun the eye, so each phase stays up at least this long.
const SHOWN_MS = [1400, 1200, 2200];

/** The phase on screen: follows the import one phase at a time, never faster than people can read. */
export function useShownPhase(current: Ref<WebsiteImport | null>) {
  const targetPhase = computed(() => importPhase(current.value));
  const phase = ref(targetPhase.value);
  const phaseTimer = useTimeoutFn(advance, () => SHOWN_MS[phase.value] ?? 0, {
    immediate: false,
  });

  watch(
    [() => current.value?.name, targetPhase],
    ([name, now], [before, last]) => {
      // another import, or this one reading on
      if (name !== before || now < last) return restart();
      if (!phaseTimer.isPending.value) advance();
    }
  );

  function restart() {
    phase.value = targetPhase.value;
    phaseTimer.start();
  }

  function advance() {
    if (phase.value >= targetPhase.value) return;
    phase.value = hasNothingToShow() ? PHASE.closed : phase.value + 1;
    if (phase.value < PHASE.closed) phaseTimer.start();
  }

  /** It failed, was stopped by hand, or made no draft, so there is no success to walk through. */
  function hasNothingToShow() {
    if (targetPhase.value < PHASE.closed) return false;
    const { status, stopped_reason, drafts_created } = current.value!;
    return (
      status === "Failed" || stopped_reason === "cancelled" || !drafts_created
    );
  }

  return phase;
}

function importPhase(current: WebsiteImport | null): number {
  if (!current) return PHASE.find;
  if (!RUNNING.includes(current.status ?? "")) return PHASE.closed;
  if (current.phase === "drafting") return PHASE.draft;
  // a resumed import reads on at once, from the pages its first part found
  return current.pages_crawled ? PHASE.read : PHASE.find;
}

/** Pages the import has read, and how many it may read. A resumed import counts on from the pages read before. */
export function pagesSoFar(current: WebsiteImport) {
  const { pages_crawled = 0, page_limit = Infinity } = current;
  // unknown until the first page of this visit arrives
  const found = current.pages_found ?? 0;
  return { read: pages_crawled, toRead: Math.min(found, page_limit) };
}

type Pages = ReturnType<typeof pagesSoFar>;
// a pace from the first seconds swings too much to show
const STEADY_MS = 3000;

/** Minutes until the pages left are read, at the pace seen on this page. Null until the pace is steady. */
export function useMinutesLeft(pages: Ref<Pages>) {
  let first = { at: Date.now(), read: pages.value.read };
  const minutes = ref<number | null>(null);

  watch(pages, ({ read, toRead }) => {
    // another import, or this one reading on
    if (read < first.read) first = { at: Date.now(), read };
    const elapsed = Date.now() - first.at;
    const pace = (read - first.read) / elapsed;
    const isKnown = elapsed >= STEADY_MS && pace > 0 && toRead > read;
    minutes.value = isKnown ? Math.ceil((toRead - read) / pace / 60000) : null;
  });

  return minutes;
}
